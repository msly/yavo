"""D20 compile-only API boundary. Never builds or runs a Yavo program."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

OPEN = 'var l = http.listenOwned() catch _ { return }'
ACCEPT = 'var c = http.acceptOwned(l, 128, 100) catch _ { return }'
FAKE = """struct Fake {
    fn answer(inout self, status: int, body: str, timeoutMs: int) -> () ! HttpError {}
    fn shutdown(inout self) -> () ! HttpError {}
}
"""
SHADOW = """interface Reply {
    fn answer(inout self, status: int, body: str, timeoutMs: int) -> () ! HttpError
    fn shutdown(inout self) -> () ! HttpError
}
"""
CONSTRUCT = 'let tmp = http.HttpConnection{state: Box(Fake{}), target: String{}, method: String{}, body: String{}}'


def cases():
    # Every program reaches the actual public factories first. The expected
    # rejection is on the final statement unless marked with '@' in a helper.
    yield 'normal', None, 'let _ = http.respondOwned(&c, 200, "ok", 100)\nlet _ = http.closeListener(&l)', ''
    yield 'move', None, 'var a = l\nvar b = c\nlet _ = http.closeConnection(&b)\nlet _ = http.closeListener(&a)', ''
    yield 'legacy', None, 'let n = http.listen() catch _ { return }\nlet _ = http.port(n)\nlet _ = http.close(n)', ''
    # Positive boundary controls: fields are visible. Operations behind the
    # private interface must be safe even if users bypass a wrapper function.
    yield 'projection', None, ('let _ = l.state.number()\nlet _ = c.state.answer(200, "ok", 100)\n'
                               'let _ = c.state.shutdown()\nlet _ = l.state.shutdown()'), ''
    yield 'same-kind-swap', None, 'var d = http.acceptGetOwned(l, 100) catch _ { return }\nswap(&c.state, &d.state)', ''
    for name, expr in {
        'accept-connection': 'http.acceptOwned(c, 128, 100)',
        'reply-listener': 'http.respondOwned(&l, 200, "ok", 100)',
        'port-integer': 'http.listenerPort(1)',
        'close-mixed': 'http.closeConnection(&l)',
        'legacy-close-owner': 'http.close(c)',
        'legacy-port-owner': 'http.port(l)',
        'listener-number': 'http.HttpListener{state: 7}',
        'swap-mixed': 'swap(&l.state, &c.state)',
    }.items():
        yield name, 'E0001', 'let _ = ' + expr, ''
    for role, var, type_name, concrete in [
        ('listener', 'l', 'HttpListener', 'ListenerState'),
        ('connection', 'c', 'HttpConnection', 'ReplyState'),
    ]:
        for name, code, statement in [
            ('use-after-move', 'E0402', 'let moved = $\nlet _ = $'),
            ('clone-owner', 'E0010', 'let _ = $.clone()'),
            ('clone-state', 'E0010', 'let _ = $.state.clone()'),
            ('explicit-drop', 'E0010', '$.state.drop()'),
            ('clone-vector', 'U0001', 'let v = [$]\nlet _ = v.clone()'),
            ('extract', 'E0401', 'let extracted = $.state'),
            ('take', 'E0405', 'let _ = take(&$.state)'),
            ('read-token', 'U0001', 'let n = $.state.token'),
            ('write-token', 'E0001', '$.state.token = 1'),
            ('raw-socket', 'E0010', 'let n = $.socket'),
            ('forge', 'E0010', 'let _ = http.' + concrete + '{token: 7}'),
        ]:
            yield role + '-' + name, code, statement.replace('$', var), ''
        yield role + '-borrow', 'E0401', 'let copy = duplicate(' + var + ')', (
            f'fn duplicate(x: {type_name}) -> {type_name} {{ @return x }}\n')
        yield role + '-alias', 'E0102', f'pair(&{var}, &{var})', (
            f'fn pair(a: inout {type_name}, b: inout {type_name}) {{}}\n')
    yield 'empty-listener', 'E0018', 'let _ = http.HttpListener{}', ''
    yield 'fake-listener', 'E0010', '', 'struct Stub { @slot: Box[http.Listening + Send + Sync] }\n'
    yield 'fake-shape', 'E0001', CONSTRUCT, FAKE
    yield 'fake-explicit', 'E0010', CONSTRUCT, FAKE.replace('struct Fake {', '@struct Fake: http.Reply {')
    yield 'fake-shadow', 'E0001', CONSTRUCT, SHADOW + FAKE.replace('struct Fake {', 'struct Fake: Reply {')


def check(compiler, source):
    results = []
    for name, code, body, helper in cases():
        text = 'use std/http\n' + helper + 'fn main() {\n' + OPEN + '\n' + ACCEPT + '\n' + body + '\n}\n'
        line = text[:text.index('@')].count('\n') + 1 if '@' in text else text.count('\n') - 1
        data = text.replace('@', '').encode()
        source.write_bytes(data)
        p = subprocess.run([compiler, 'check', source.name, '--json'], cwd=source.parent,
                           capture_output=True, timeout=20)
        report = json.loads(p.stdout)
        errors = report['diagnostics']
        expected = [(source.name, line, code)] if code else []
        got = [(d['file'], d['line'], d['code']) for d in errors]
        if (p.returncode != int(bool(code)) or got != expected or
                report['source_sha256'] != hashlib.sha256(data).hexdigest()):
            raise AssertionError((name, expected, got, p.returncode, errors, p.stderr[:500]))
        results.append([name, code or 'ok'])
    print(json.dumps({'accepted': sum(x[1] == 'ok' for x in results),
                      'rejected': sum(x[1] != 'ok' for x in results), 'cases': results}))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as scratch:
        check(Path(sys.argv[1]).resolve(strict=True), Path(scratch) / 'probe.yv')

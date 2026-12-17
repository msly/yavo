"""D25 -> D26 HTTP compatibility and privacy gate. Check only, never execute probes."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import tempfile

EXPERIMENTS = Path(__file__).resolve().parents[2]
D20 = EXPERIMENTS / 'yv-d20-http/negative/check.py'
D22 = EXPERIMENTS / 'yv-d22-compare/repro'
RENAME = {'listenOwned': 'listen', 'listenerPort': 'port', 'acceptGetOwned': 'accept',
          'acceptOwned': 'acceptRequest', 'respondOwned': 'respond'}
MISSING = 'unknown struct field'


def digest(data):
    return sha256(data).hexdigest()


def migrated(src):
    for before, after in RENAME.items():
        src = src.replace('http.' + before + '(', 'http.' + after + '(')
    return src


def d20_cases():
    # Load only the pinned local fixture generator, not its check() or main().
    if digest(D20.read_bytes()) != '813f52d1101448b9c1e576c97a246a6064650e6e156e348f98323ab65b072c31':
        raise AssertionError('historical D20 fixture changed')
    d20 = runpy.run_path(str(D20))
    for name, old, body, helper in d20['cases']():
        src = ('use std/http\n' + helper + 'fn main() {\n' + d20['OPEN'] +
               '\n' + d20['ACCEPT'] + '\n' + body + '\n}\n')
        line = src[:src.index('@')].count('\n') + 1 if '@' in src else src.count('\n') - 1
        src = src.replace('@', '')
        # Re-run the two previously allowed .state cases *unchanged*. Then
        # migrate only the function names, so a missing factory cannot pass
        # as rejection of an external field access.
        if name in ('projection', 'same-kind-swap'):
            yield 'original', name, src, (None, 0, ''), src, ('E0010', 3, "function 'listenOwned'")
        code, message, target = old, '', line
        if name in ('legacy', 'legacy-close-owner'):
            code, message = 'E0010', "function 'close'"
        elif name == 'legacy-port-owner':
            code = None  # port now accepts precisely this listener
        elif name == 'empty-listener':
            code, message = 'E0010', "private field 'HttpListener.token'"
        elif name == 'projection':
            code, message, target = 'E0010', MISSING, 5
        elif ('.state' in body or '{state:' in body) and name != 'fake-explicit':
            code, message = 'E0010', MISSING
        yield 'migrated', name, src, (old, line, ''), migrated(src), (code, target, message)


def d22_cases():
    for op in ('eq', 'ne'):
        for prefix in ('compare', 'minimal'):
            name = f'{prefix}-{op}'
            src = (D22 / (name + '.yv')).read_text()
            if prefix == 'compare':
                yield 'comparison', name, src, ('E0501', 6, 'Box[Interface]'), migrated(src), ('E0010', 6, MISSING)
            else:
                want = ('E0501', 2, 'Box[Interface]')
                yield 'comparison', name, src, want, src, want


def new_cases():
    pre = ('var l = http.listen() catch _ { return }\n'
           'var c = http.acceptRequest(l, 128, 100) catch _ { return }\n')

    def case(name, body, code=None, needle='', helper=''):
        src = 'use std/{http, tcp}\n' + helper + 'fn main() {\n' + pre + body + '\n}\n'
        line = src[:src.index('^')].count('\n') + 1 if '^' in src else src.count('\n') - 1
        return 'boundary', name, None, None, src, (code, line, needle)

    for name, body in {
        'get-only': 'var g = http.accept(l, 100) catch _ { return }\nlet _ = http.closeConnection(&g)',
        'metadata': 'c.body = "new".toString()\nprintln(c.target)\nprintln(c.method)',
        'integer-port': 'let n: int = http.port(l) catch _ { return }\nlet _ = http.get(n, "/", 1)\nlet _ = http.post(n, "/", "{}", 1)',
        'whole-swap': 'var d = http.accept(l, 100) catch _ { return }\nswap(&c, &d)',
    }.items():
        yield case(name, body)
    yield case('generic-move', 'var a = relay[HttpListener](l)\nvar b = relay[HttpConnection](c)\n'
               'let _ = http.closeConnection(&b)\nlet _ = http.closeListener(&a)',
               helper='fn relay[T](x: sink T) -> T { return x }\n')
    for call in ('listenOwned()', 'listenerPort(l)', 'acceptGetOwned(l, 100)', 'acceptOwned(l, 128, 100)',
                 'respondOwned(&c, 200, "", 100)', 'close(1)', 'closeSocket(1)',
                 'sendResponse(1, 200, "", 100)', 'acceptIncoming(l, true, 8, 100)'):
        name = call.split('(')[0]
        yield case('hidden-' + name, 'let _ = http.' + call, 'E0010', "no exported function '" + name + "'")
    for name, body in {
        'integer-listener': 'let n: int = http.listen() catch _ { return }',
        'integer-accept': 'let _ = http.accept(1, 100)',
        'integer-acceptRequest': 'let _ = http.acceptRequest(1, 128, 100)',
        'integer-response': 'var id = 1\nlet _ = http.respond(&id, 200, "", 100)',
        'integer-close': 'var id = 1\nlet _ = http.closeConnection(&id)',
        'connection-as-listener': 'let _ = http.closeListener(&c)',
        'response-without-borrow': 'let _ = http.respond(c, 200, "", 100)',
        'wrong-type-swap': 'swap(&l, &c)',
    }.items():
        yield case(name, body, 'E0001')
    for var, typ in [('l', 'HttpListener'), ('c', 'HttpConnection')]:
        needle = "private field '" + typ + ".token'"
        for name, body in {
            'read': 'let n = $.^token',
            'mutate': '$.^token = 7',
            'borrow': 'touch(&$.^token)',
            'take': 'let n = take(&$.^token)',
            'replace': 'let n = replace(&$.^token, 1)',
            'swap': 'var n = 1\nswap(&n, &$.^token)',
            'tuple': 'let p = ($, 0)\nprintln(p.0.^token)',
            'array': 'let v = [$]\nlet n = v[0].^token',
            'forge': 'let v = http.' + typ + '{^token: 1}',
            'shorthand': 'let token = 1\nlet v = ' + typ + '{^token}',
            'empty': 'let v = ^' + typ + '{}',
        }.items():
            yield case(typ + '-' + name, body.replace('$', var), 'E0010', needle,
                       'fn touch(x: inout int) {}\n' if name == 'borrow' else '')
        for name, body, helper in [
            ('generic-read', 'println(peek[' + typ + '](' + var + '))', 'fn peek[T](x: T) -> int { return x.^token }\n'),
            ('generic-write', 'set[' + typ + '](&' + var + ')', 'fn set[T](x: inout T) { x.^token = 7 }\n'),
            ('generic-forge', 'let x = make[' + typ + ']()', 'fn make[T]() -> T { return T{^token: 1} }\n'),
        ]:
            yield case(typ + '-' + name, body, 'E0010', needle, helper)
        yield case(typ + '-manual-drop', var + '.drop()', 'E0801')
        yield case(typ + '-take-owner', 'let n = take(&' + var + ')', 'E0405')
        yield case(typ + '-read-state', 'let _ = ' + var + '.state', 'E0010', MISSING)
        yield case(typ + '-tcp-close', 'let _ = tcp.close(' + var + ')', 'E0001', 'expected int, found ' + typ)
        yield case(typ + '-tcp-token', 'let _ = tcp.close(' + var + '.^token)', 'E0010', needle)
    # The separately imported tcp module is a low-level API, not a sandbox.
    yield case('public-tcp', 'let id: int = tcp.listen() catch _ { return }\nlet _ = tcp.close(id)')
    for typ in ('HttpRequest', 'HttpIncoming'):
        yield case('raw-' + typ, 'let _ = http.' + typ + '{socket: 1}', 'E0010', "no exported type '" + typ + "'")
    yield case('all-fields', 'let c2 = HttpConnection{target: String{}, method: String{}, body: String{}, ^token: 1}',
               'E0010', "private field 'HttpConnection.token'")
    yield case('swap-tokens', 'swap(&l.^token, &c.token)', 'E0010', "private field 'HttpListener.token'")


def check(compiler, entry, marked, want):
    code, line, needle = want
    data = marked.replace('^', '').encode()
    entry.write_bytes(data)
    p = subprocess.run([compiler, 'check', entry.name, '--json'], cwd=entry.parent,
                       capture_output=True, timeout=20)
    doc = json.loads(p.stdout)
    errors = doc['diagnostics']
    got = [(d['file'], d['line'], d['code']) for d in errors]
    if (p.returncode != int(bool(code)) or p.stderr or doc['source_sha256'] != digest(data)
            or got != ([(entry.name, line, code)] if code else [])
            or (needle and needle not in errors[0]['message'])
            or ('^' in marked and errors[0]['primary']['start'] != len(marked.split('^')[0].encode()))):
        raise AssertionError((want, p.returncode, errors, p.stderr[:300]))
    row = dict(source=digest(data), report=digest(p.stdout), status=code or 'accepted')
    if errors:
        row.update(line=errors[0]['line'], column=errors[0]['column'], message=errors[0]['message'])
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('old', type=Path)
    ap.add_argument('new', type=Path)
    ap.add_argument('--scratch', type=Path, required=True)
    args = ap.parse_args()
    old, new = args.old.resolve(strict=True), args.new.resolve(strict=True)
    rows = []
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True)) as wd:
        entry = Path(wd) / 'probe.yv'
        for group, name, before, expected, after, want in [*d20_cases(), *d22_cases(), *new_cases()]:
            row = dict(group=group, name=name)
            try:
                if before:
                    row['old'] = check(old, entry, before, expected)
                row['new'] = check(new, entry, after, want)
            except Exception as exc:
                raise AssertionError((group, name)) from exc
            rows.append(row)
    print(json.dumps(dict(old_sha256=digest(old.read_bytes()), new_sha256=digest(new.read_bytes()),
                          groups=Counter(r['group'] for r in rows), total=len(rows),
                          old=Counter(r['old']['status'] for r in rows if 'old' in r),
                          new=Counter(r['new']['status'] for r in rows),
                          private=sum('private field' in r['new'].get('message', '') for r in rows),
                          cases=rows), indent=2))


if __name__ == '__main__':
    main()

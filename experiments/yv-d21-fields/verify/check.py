"""D21 two-file differential. Only 'check --json'; never compile or run fixtures.

Example: python3 -B check.py /path/to/old-yavo /path/to/new-yavo --scratch /work
Use --controls-only with just old-yavo to qualify fixtures ahead of bootstrap.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


OWNER = Path(__file__).with_name('owner.yv').read_text(encoding='utf-8')
# Do not strip "private:" (a field actually named private).
OPEN = OWNER.replace('    private ', '    ')
HELPERS = """fn change(x: inout int) { x = 9 }
fn consume(h: sink Handle) { println(h.number()) }
fn pair(a: inout Handle, b: inout Handle) {}
"""
USER = 'var h = owner.open(5)\n'
PRIVATE = 'private'
OK = 'ok'


def fixtures():
    # name, body, expected (marked), helper, expected (unmarked). A ^ before
    # an identifier pins the exact leading byte of a new privacy diagnostic.
    for name, body in {
        'factory-and-move': USER + 'var m = h\nconsume(m)',
        'public-field': 'var m = owner.mixed()\nchange(&m.visible)\nprintln(m.visible)',
        'optional-factory': 'let m = owner.maybe()',
        'ordinary-field': 'var x = Legacy{private: 0, raw: 3}\nx.private = 7\nchange(&x.raw)',
        'private-as-identifier': 'let private = 1\nlet x = owner.Legacy{private, raw: private}',
        'generic-owner': 'let p = owner.pack(9)\nprintln(owner.unpack(p))\nprintln(p.label())',
        'generic-owner-string': 'let p = owner.pack("sample".toString())\nprintln(p.visible)',
        'generic-owner-drop': 'let p = owner.pack[Handle](owner.open(9))\nprintln(p.label())',
        'generic-methods': 'var w = owner.wrap(13)\nw.set(2)\nprintln(w.read())\nprintln(w.data)',
        'different-specializations': 'println(owner.unpack[bool](owner.pack(true)))\nprintln(owner.unpack[int](owner.pack(7)))',
        'public-projection': USER + 'let p = (h, 7)\nlet (m, v) = p\nprintln(m.number())',
        'same-kind-swap': USER + 'var other = owner.open(6)\nswap(&other, &h)',
    }.items():
        yield name, body, OK, '', OK
    yield 'shadow-local-type', 'let x = Handle{raw: 1}\nprintln(x.raw)', OK, \
        'struct Handle { raw: int }\n', OK
    yield 'same-word-function', 'println(private(4))', OK, 'fn private(private: int) -> int { return private }\n', OK

    for name, body in {
        'read': 'let n = h.^raw',
        'write': 'h.^raw = 2',
        'update': 'h.^raw += 2',
        'read-temporary': 'let n = owner.open(3).^raw',
        'read-parens': 'let n = (h).^raw',
        'borrow': 'change(&h.^raw)',
        'take': 'let n = take(&h.^raw)',
        'replace': 'let n = replace(&h.^raw, 0)',
        'swap': 'var a = 4\nswap(&a, &h.^raw)',
        'nested-field': 'var p = (h, 4)\nlet n = p.0.^raw',
        'interpolation': 'println("value=${h.^raw}")',
        'array-index': 'let v = [h]\nlet n = v[0].^raw',
    }.items():
        yield name, USER + body, PRIVATE, '', OK
    for name, body in {
        'qualified': 'let x = owner.Handle{^raw: 7}',
        'short': 'let x = Handle{^raw: 7}',
        'shorthand': 'let raw = 3\nlet x = owner.Handle{^raw}',
        'short-shorthand': 'let raw = 3\nlet x = Handle{^raw}',
        'default-omitted': 'let x = ^owner.Mixed{visible: 7}',
        'default-explicit': 'let x = Mixed{visible: 1, ^raw: 0}',
        'optional-omitted': 'let x = ^Maybe{}',
        'optional-explicit': 'let x = owner.Maybe{^raw: none}',
        'borrow-text': 'let t = owner.text()\nprintln(t.^data)',
        'method-text': 'var t = owner.text()\nt.^data.push("!")',
        'generic-constructor': 'let p = owner.Packet[int]{^payload: 2}',
        'generic-short': 'let payload = 2\nlet p = Packet[int]{^payload}',
        'generic-read': 'let p = owner.pack(3)\nprintln(p.^payload)',
        'generic-write': 'var p = owner.pack(3)\np.^payload = 7',
        'generic-borrow': 'var p = owner.pack(3)\nchange(&p.^payload)',
        'second-specialization': 'let a = owner.pack(4)\nlet b = owner.pack(true)\nprintln(b.^payload)',
        'nested-drop': 'let p = owner.wrap[Handle](owner.open(9))\nprintln(p.data.^raw)',
        'generic-owner-field': 'let p = owner.wrap[Handle](owner.open(9))\nprintln(p.^key)',
        'shadow-local-value': 'let m = owner.open(7)\nlet owner = 1\nprintln(m.^raw)',
    }.items():
        yield name, body, PRIVATE, '', OK
    yield 'shadow-foreign-type', 'let x = owner.Handle{^raw: 1}', PRIVATE, 'struct Handle { raw: int }\n', OK
    yield 'private-in-helper', 'println(read(owner.open(3)))', PRIVATE, \
        'fn read(h: owner.Handle) -> int { return h.^raw }\n', OK
    yield 'caller-generic', 'println(read[int](owner.pack(3)))', PRIVATE, \
        'fn read[T: Copy](p: Packet[T]) -> T { return p.^payload }\n', OK
    yield 'caller-generic-construct', 'let x = make(7)', PRIVATE, \
        'fn make[T](payload: sink T) -> Packet[T] { return Packet[T]{^payload} }\n', OK
    yield 'caller-generic-method', 'let x = Outside[int]{n: 1}\nprintln(x.read(owner.open(3)))', PRIVATE, \
        'struct Outside[T] {\nn: T\nfn read(self, h: Handle) -> int { return h.^raw }\n}\n', OK
    yield 'generic-param-owner', 'println(owner.rawOf[Handle](owner.open(1)))', OK, '', OK
    yield 'generic-param-owner-construct', 'let x = owner.empty[Maybe]()', OK, '', OK
    yield 'generic-param-read', 'println(read[Handle](owner.open(1)))', PRIVATE, \
        'fn read[T](v: T) -> int { return v.^raw }\n', OK
    yield 'generic-param-construct', 'let x = forge[Handle]()', PRIVATE, \
        'fn forge[T]() -> T { return T{^raw: 1} }\n', OK
    yield 'generic-param-omitted', 'let x = forge[Maybe]()', PRIVATE, \
        'fn forge[T]() -> T { return ^T{} }\n', OK
    # The generic definition is in the importer in the previous cases.
    # Reverse direction: a caller must not lend its own field privileges
    # to a generic function defined in a different module.
    local = 'struct Local {\n    private raw: int = 0\n}\n'
    yield 'owner-generic-cross-read', 'println(owner.rawOf[Local](Local{}))', PRIVATE, local, OK
    yield 'owner-generic-cross-construct', 'let x = owner.empty[Local]()', PRIVATE, local, OK
    # D20 checks bodies of generic definitions only on instantiation. Leaving
    # such a function unused cannot evaluate it or serve as an access bypass.
    yield 'uncalled-template', 'let x = owner.open(3)', OK, \
        'fn read[T: Copy](p: Packet[T]) -> T { return p.payload }\n', OK

    for name, (body, code) in {
        'use-after-move': ('let m = h\nprintln(h.number())', 'E0402'),
        'use-after-sink': ('consume(h)\nconsume(h)', 'E0402'),
        'overlap': ('pair(&h, &h)', 'E0102'),
        'clone': ('let x = h.clone()', 'E0010'),
        'vec-clone': ('let v = [h]\nlet w = v.clone()', 'U0001'),
        'explicit-drop': ('h.drop()', 'E0801'),
        'no-default': ('let x = take(&h)', 'E0405'),
        'no-struct-pattern': ('let Handle{raw} = h', 'E0020'),
        'no-anonymous-pattern': ('let {raw} = h', 'E0020'),
        'not-a-tuple': ('let (a, b) = h', 'E0001'),
        'unknown-field': ('println(h.missing)', 'E0010'),
    }.items():
        yield name, USER + body, code, '', code
    yield 'missing-required', 'let h = ^owner.Handle{}', PRIVATE, '', 'E0018'
    yield 'cannot-copy-borrow', 'let m = duplicate(owner.open(1))', 'E0401', \
        'fn duplicate(h: Handle) -> Handle { return h }\n', 'E0401'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(yavo, root, entry, expect, location=None):
    proc = subprocess.run([yavo, 'check', entry, '--json'], cwd=root,
                          capture_output=True, timeout=20)
    doc = json.loads(proc.stdout)
    if proc.returncode != int(expect != OK) or proc.stderr:
        raise AssertionError((expect, proc.returncode, proc.stderr[:300], doc['diagnostics']))
    if doc['source_sha256'] != sha((root / entry).read_bytes()):
        raise AssertionError('entry hash mismatch')
    for source in doc['sources']:
        if source['sha256'] != sha((root / source['path']).read_bytes()):
            raise AssertionError('source hash mismatch')
    errors = doc['diagnostics']
    codes = [] if expect == OK else ['E0010' if expect == PRIVATE else expect]
    if [d['code'] for d in errors] != codes:
        raise AssertionError((expect, errors))
    if expect == PRIVATE:
        d = errors[0]
        if 'private' not in d['message'] or (d['file'], d['primary']['start']) != location:
            raise AssertionError((location, d))
    return proc.stdout, errors


def run(args, root):
    (root / 'pkg').mkdir()
    module = root / 'pkg/owner.yv'
    rows = []
    validated_old = False
    for name, body, expected, extra, control in fixtures():
        try:
            helpers = HELPERS if name not in ('shadow-local-type', 'shadow-foreign-type') else ''
            entry = 'owner.yv' if name == 'read' else 'main.yv'  # same basename, different module
            text = 'use pkg/owner\n' + helpers + extra + 'fn main() {\n' + body + '\n}\n'
            location = None
            if name.startswith('owner-generic-cross-'):
                target = 'raw }' if name.endswith('read') else 'T{}'
                location = ('pkg/owner.yv', len(OWNER[:OWNER.rindex(target)].encode()))
            elif expected == PRIVATE:
                if text.count('^') != 1:
                    raise AssertionError('fixture missing location marker')
                location = (entry, len(text[:text.index('^')].encode()))
            data = text.replace('^', '')
            (root / entry).write_bytes(data.replace('    private ', '    ').encode())
            module.write_bytes(OPEN.encode())
            baseline, before = check(args.old, root, entry, control)
            record = dict(name=name, control=control, baseline_sha256=sha(baseline))
            if args.new:
                candidate, _ = check(args.new, root, entry, control)
                if baseline != candidate:
                    raise AssertionError('unmarked JSON differs')
            module.write_bytes(OWNER.encode())
            (root / entry).write_bytes(data.encode())
            if not validated_old:
                check(args.old, root, entry, 'E0020')
                validated_old = True
            if args.new:
                marked, after = check(args.new, root, entry, expected, location)
                if expected != PRIVATE and before != after:
                    raise AssertionError(('changed legacy diagnostic', before, after))
                record.update(marked=expected, marked_sha256=sha(marked), diagnostics=after)
            rows.append(record)
        except Exception as exc:
            raise AssertionError(name) from exc
    result = dict(old_sha256=sha(args.old.read_bytes()), cases=len(rows), old_marker='E0020',
                  old_ok=sum(r['control'] == OK for r in rows), trials=rows)
    if args.new:
        result.update(new_sha256=sha(args.new.read_bytes()), unmarked_identical=len(rows),
                      marked_ok=sum(r['marked'] == OK for r in rows),
                      privacy_rejects=sum(r['marked'] == PRIVATE for r in rows),
                      legacy_rejects=sum(r['marked'] not in (OK, PRIVATE) for r in rows))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old', type=Path)
    parser.add_argument('new', type=Path, nargs='?')
    parser.add_argument('--controls-only', action='store_true')
    parser.add_argument('--scratch', type=Path, required=True)
    opts = parser.parse_args()
    if bool(opts.new) == opts.controls_only:
        parser.error('provide old new or old --controls-only')
    opts.old = opts.old.resolve(strict=True)
    if opts.new:
        opts.new = opts.new.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=opts.scratch, prefix='field-diff-') as scratch:
        print(json.dumps(run(opts, Path(scratch)), indent=2))

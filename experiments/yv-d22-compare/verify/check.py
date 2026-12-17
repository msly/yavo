"""D22: compare check --json and emit-c for D21 vs D22 without invoking C tools.

python3 -B check.py /path/to/d21 /path/to/d22 --scratch /work
Omit d22 and add --controls-only to qualify only the D21 side.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

DYN = 'Box[Interface] does not implement Eq or Ord'
READ = """interface Read { fn value(self) -> int }
struct Value: Read {
    n: int
    fn value(self) -> int { return self.n }
}
"""
PAIR = """let a: Box[Read] = Box(Value{n: 1})
let b: Box[Read] = Box(Value{n: 2})
"""
PROTO = """struct Point: Eq {
    n: int
    fn eq(self, other: &Point) -> bool { return self.n == other.n }
}
struct Key: Ord {
    n: int
    fn cmp(self, other: &Key) -> Ordering {
        if self.n < other.n { return .Less }
        if self.n > other.n { return .Greater }
        return .Equal
    }
}
"""
WRAP = 'struct Holder[T] { item: T }\n'
WRAPPED = PAIR + """let x = Holder[Box[Read]]{item: a}
let y = Holder[Box[Read]]{item: b}
"""
GENERIC = 'fn compare[T](a: T, b: T) -> bool { return a ^== b }\n'


def fixtures():
    # name, declarations, main body, expected difference or legacy error.
    for label, op in [('eq', '=='), ('ne', '!='), ('lt', '<'), ('le', '<='), ('gt', '>'), ('ge', '>=')]:
        yield label, READ, PAIR + f'println(a ^{op} b)', DYN
    for cap in ['Send', 'Sync', 'Send + Sync']:
        pair = PAIR.replace('Box[Read]', f'Box[Read + {cap}]')
        yield 'cap-' + cap, READ, pair + 'println(a ^!= b)', DYN
    yield 'alias', READ, PAIR.splitlines(keepends=True)[0] + 'println(a ^== a)', DYN
    yield 'nested', READ + 'struct Inner { item: Box[Read] }\nstruct Outer { inner: Inner }\n', PAIR + """
let x = Outer{inner: Inner{item: a}}
let y = Outer{inner: Inner{item: b}}
println(x.inner.item ^!= y.inner.item)""", DYN
    yield 'generic-field', READ + WRAP, WRAPPED + 'println(x.item ^== y.item)', DYN
    yield 'generic-inferred', READ + GENERIC, PAIR + 'println(compare(1, 2))\nprintln(compare(a, b))', DYN
    yield 'generic-explicit', READ + GENERIC.replace('==', '!='), PAIR + 'println(compare[Box[Read]](a, b))', DYN
    yield 'receiver', READ + """struct Cell {
    item: Box[Read]
    fn same(self, other: Box[Read]) -> bool { return self.item ^== other }
}
""", PAIR + 'let x = Cell{item: a}\nprintln(x.same(b))', DYN
    yield 'temporary', READ + 'fn make(n: int) -> Box[Read] { return Box(Value{n: n}) }\n', \
        'println(make(1) ^!= make(2))', DYN
    yield 'erased-eq', READ.replace(': Read {', ': Read + Eq {').replace('    n: int',
        '    n: int\n    fn eq(self, other: &Value) -> bool { return self.n == other.n }'), \
        PAIR + 'println(a ^== b)', DYN

    # Byte-for-byte positive controls, including the distinct concrete Box path.
    yield 'dispatch', READ, PAIR + 'println(a.value() == b.value())\nprintln(a.value() < b.value())', None
    yield 'generic-dispatch', READ + WRAP, WRAPPED + 'println(x.item.value() != y.item.value())', None
    yield 'static', READ + 'fn same[T: Read](x: T, y: T) -> bool { return x.value() == y.value() }\n', \
        'println(same(Value{n: 1}, Value{n: 2}))', None
    yield 'generic-int', GENERIC.replace('^', ''), 'println(compare(1, 2))', None
    yield 'eq-ord', PROTO + """fn eqv[T: Eq](a: T, b: T) -> bool { return a == b }
fn less[T: Ord](a: T, b: T) -> bool { return a < b }
""", """let p = Point{n: 1}
let a = Key{n: 1}
let b = Key{n: 2}
println(eqv(p, p) && p != Point{n: 2})
println(less(a, b) && a <= b && b > a && b >= a && a != b && a == a)""", None
    yield 'scalar', 'enum Label { A, B }\n', """let n: f64 = 1.25
println(n != n && n <= 2.0)
println(1 == 2 || 3 > 4)
println(true != false && Label.A != Label.B)
println("x" < "y" && "z".toString() == "z")""", None
    yield 'concrete-box', READ, PAIR.replace(': Box[Read]', '') + 'println(a == b)\nprintln(a != b)', None

    # Original failures must retain their messages and precedence.
    yield 'plain-struct', READ, 'let v = Value{n: 1}\nprintln(v == v)', 'E0501'
    yield 'eq-not-ord', PROTO, 'let p = Point{n: 2}\nprintln(p < p)', 'E0501'
    yield 'type-mismatch', READ, PAIR + 'println(a == 7)', 'E0001'
    yield 'bool-order', '', 'println(false < true)', 'E0001'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def probe(yavo, root, source, expected, span):
    def invoke(*argv):
        return subprocess.run([yavo, *argv], cwd=root, timeout=15, capture_output=True)

    out = root / 'out.c'
    check = invoke('check', 'main.yv', '--json')
    emit = invoke('emit-c', 'main.yv', '-o', out.name)
    doc = json.loads(check.stdout)
    errors = doc['diagnostics']
    code = 'E0501' if expected == DYN else expected
    rc = int(code is not None)
    if (check.returncode, emit.returncode) != (rc, rc) or check.stderr or emit.stdout:
        raise AssertionError((check.returncode, emit.returncode, check.stderr, emit.stdout, emit.stderr, errors))
    if doc['source_sha256'] != sha(source) or [d['code'] for d in errors] != ([code] if code else []):
        raise AssertionError((code, errors))
    if expected == DYN:
        d = errors[0]
        p = d['primary']
        if d['message'] != DYN or d['file'] != 'main.yv' or (p['start'], p['end']) != span:
            raise AssertionError((span, d))
        line = source[:span[0]].count(b'\n') + 1
        column = span[0] - source.rfind(b'\n', 0, span[0])
        text = f'main.yv:{line}:{column}: E0501: {DYN}\n'.encode()
        if emit.stderr != text or (d['line'], d['column']) != (line, column):
            raise AssertionError((text, emit.stderr, d))
    if out.exists() != (not rc) or bool(emit.stderr) != bool(rc):
        raise AssertionError((out.exists(), emit.stderr))
    data = None
    if not rc:
        data = out.read_bytes()
        out.unlink()
        if not data:
            raise AssertionError('empty C output')
    return check.stdout, emit.stderr, data


def run(args, root):
    rows = []
    for name, decls, body, expected in fixtures():
        try:
            text = decls + 'fn main() {\n' + body + '\n}\n'
            span = None
            if expected == DYN:
                before, after = text.split('^')
                start = len(before.encode())
                span = (start, start + (2 if after[1] == '=' else 1))
                text = before + after
            data = text.encode()
            (root / 'main.yv').write_bytes(data)
            old = probe(args.old, root, data, None if expected == DYN else expected, None)
            row = dict(name=name, source_sha256=sha(data), old_json_sha256=sha(old[0]),
                       old_c_sha256=sha(old[2]) if old[2] else None)
            if args.new:
                new = probe(args.new, root, data, expected, span)
                if expected != DYN and old != new:
                    raise AssertionError('legacy JSON, emit-c stderr or C bytes changed')
                row.update(new_json_sha256=sha(new[0]), new_c_sha256=sha(new[2]) if new[2] else None,
                           diagnostics=json.loads(new[0])['diagnostics'])
            row['kind'] = 'new_reject' if expected == DYN else 'old_reject' if expected else 'valid'
            rows.append(row)
        except Exception as exc:
            raise AssertionError(name) from exc
    counts = {k: sum(row['kind'] == k for row in rows) for k in ('new_reject', 'old_reject', 'valid')}
    return dict(old_sha256=sha(args.old.read_bytes()), new_sha256=sha(args.new.read_bytes()) if args.new else None,
                cases=len(rows), counts=counts, trials=rows)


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
    with tempfile.TemporaryDirectory(dir=opts.scratch, prefix='compare-') as scratch:
        print(json.dumps(run(opts, Path(scratch)), indent=2))

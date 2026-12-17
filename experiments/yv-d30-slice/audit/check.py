#!/usr/bin/env python3
"""Compiler controls vs the D29 one-line library overlay, independent of the frozen 25.
The compiler gate and the library gate are intentionally separate; neither uses exit 2 for regressions.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[3]
BASE = '6b649c034737bd03498b83425174608931efc1c6'
INFER = 'cannot infer every type argument; write explicit type arguments'
MAKER = """pub fn borrow(xs: []int) -> []int of xs { return xs }
pub fn via[T](xs: []T) -> []T of xs { return xs }
pub fn view(xs: []int) -> ?[]int of xs { return xs }
pub fn pair(xs: []int, n: int) -> []int of xs { return xs }
pub fn from(xs: []int, n: inout int) -> []int of xs { return xs }
pub fn make() -> Vec[int] { return [1, 2, 3] }
pub fn number() -> int { return 2 }
pub fn trim() -> String { return "abc".toString() }
pub fn len(n: int) -> str of static { return "hi" }
pub struct Data { private data: Vec[int] }
pub fn hold() -> Data { return Data{data: [1,2]} }
fn hidden(xs: []int) -> []int of xs { return xs }
"""


# The pure compiler gate is not an old-vs-old no-op: require concrete
# recoveries and original diagnostics for all paths claimed by this patch.
REQUIRED = {
    'slice', 'qualified', 'generic-argument', 'slice-after-call', 'qualified-two',
    'qualified-inout', 'boxed-base', 'instance', 'local-shadows-import', 'two-producers',
    'invalid-bound', 'unknown-bound', 'invalid-body', 'invalid-inout', 'invalid-cursor',
    'temp-view', 'borrow-slice', 'borrow-call', 'inner-error-first', 'escape',
}


def controls():
    same = 'fn pick[T](a: T, b: T) -> T { return a }'
    tie = 'fn tie[T](a: []T, b: T) {}'
    items = [
        ('left-optional', same, 'let n: ?int = none\nlet _ = pick(n, maker.number())', 'OK'),
        ('right-optional', same, 'let n: ?int = none\nlet _ = pick(maker.number(), n)', 'OK'),
        ('copy-str', 'fn accept[T:Copy](a:T) {}', 'accept(maker.trim())', 'OK'),
        ('slice-vec', 'fn accept[T](a:T,b:T) {}', 'accept(src,maker.make())', 'OK'),
        ('bound-prior', tie, 'tie(seq[0..2], 7)', 'OK'),
        ('bound-mismatch', tie, 'tie(seq[0..2], false)', 'E0001'),
        ('bound-conflict', tie, 'tie(seq, false)', 'E0001'),
        ('missing-earlier', 'fn id[T](x:T) -> T { return x }', 'let _ = id(maker.len(missing()))', 'E0010'),
        ('invalid-inner', tie, 'tie(maker.pair(missing(), true), 2)', 'E0010'),
        ('invalid-first', tie, 'tie(maker.borrow(false), 1)', 'E0001'),
        ('wrong-outer-arity', tie, 'tie(seq[0..2])', 'E0001'),
        ('literal-shadow', 'fn id[T](x:T) -> T { return x }', 'let maker="abc"\nlet _=id(maker.len())', 'OK'),
        ('inout-shadow', 'fn test[T](a:inout T) {}', 'test(&seq)', 'OK'),
    ]
    for name, decl, body, code in items:
        yield name, f'use maker\n{decl}\nfn main() {{\nvar seq = [1,2,3]\nlet src = seq[0..2]\n{body}\n}}\n', code


def calls():
    """Freeze expected old int status, not a new candidate's answer."""
    def case(name, arg, code='OK', setup='', decl='', cursor='&pos', use='println(pair[1])'):
        return name, f"""use iter
use maker
{decl}
fn main() {{
    var pos = Cursor{{}}
    var seq: Vec[int] = [1,2,3]
    let src = seq[0..3]
    {setup}
    if let pair = iter.nextAdjacent({arg}, {cursor}) {{ {use} }}
}}
""", code
    yield case('slice', 'seq[0..3]')
    yield case('qualified', 'maker.borrow(seq)')
    yield case('generic-argument', 'maker.via[int](seq[0..2])')
    yield case('slice-after-call', 'maker.borrow(seq)[0..2]')
    yield case('qualified-two', 'maker.pair(seq, 2)')
    yield case('qualified-inout', 'maker.from(seq, &i)', setup='var i = 0')
    yield case('boxed-base', 'xs[0..3]', setup='let xs = Box([1,2,3])')
    yield case('optional-local', 'a ?? src', setup='let a: ?[]int = src')
    yield case('optional-call', 'maker.view(seq) ?? src')
    yield case('nested-window', 'iter.nextAdjacent(seq, &pos) ?? src')
    yield case('static', 'Table.get(seq)', decl='struct Table { fn get(xs: []int) -> []int of xs { return xs } }')
    yield case('instance', 'table.window()', setup='let table = Table{xs:[1,2,3]}',
               decl='struct Table { xs: Vec[int]\nfn window(self) -> []int of self { return self.xs[0..2] } }')
    yield case('local-shadows-import', 'maker.borrow(seq)', setup='let maker = Table{}',
               decl='struct Table { fn borrow(self, xs: []int) -> []int of xs { return xs } }')
    yield case('two-producers', 'other.borrow(seq)', decl='use other')
    yield case('type-named-like-import', 'maker.borrow(seq)', decl='use headers')
    yield case('tuple-field', 't.0[0..2]', setup='let t = ([1,2,3], false)')
    yield case('generic-owner', 't.window()', setup='let t = Table[int]{xs:[1,2,3]}',
               decl='struct Table[T] { xs: Vec[T]\nfn window(self) -> []T of self { return self.xs[0..2] } }')
    yield case('fixed-result', 'head[int](seq)', decl='fn head[U](xs:[]int) -> []int of xs { return xs }')
    yield case('explicit-two', 'say[int,bool](seq, true)',
               decl='fn say[T,U](xs: []T, e: U) -> []T of xs { return xs }')
    yield case('explicit-bounded', 'say[int](seq)', decl='fn say[T:Copy](xs: []T) -> []T of xs { return xs }')
    yield case('generic-nested', 'say(vals)', setup='let vals: Vec[Vec[int]] = [[1,2]]',
               decl='fn say[T](xs: []Vec[T]) -> []T of xs { return xs[0][0..2] }')
    yield case('invalid-bound', 'seq[false..2]', 'E0001')
    yield case('unknown-bound', 'seq[missing()..2]', 'E0010')
    yield case('invalid-body', 'maker.pair(seq, false)', 'E0001')
    yield case('invalid-inout', 'maker.from(seq, i)', 'E0001', setup='var i = 0')
    yield case('invalid-cursor', 'maker.borrow(seq)', 'E0001', cursor='pos')
    yield case('temp-view', 'maker.make()', 'E0305')
    yield case('borrow-slice', 'seq[0..2]', 'E0102', use='seq.push(4)\nprintln(pair[1])')
    yield case('borrow-call', 'maker.borrow(seq)', 'E0102', use='seq.push(4)\nprintln(pair[1])')
    yield case('inner-error-first', 'maker.pair(missing(), true)', 'E0010', cursor='pos')
    yield case('private-member', 'box.data[0..2]', 'E0010', setup='let box = maker.hold()')
    yield case('unexported', 'maker.hidden(seq)', 'E0010')
    yield case('absent', 'maker.missing(seq)', 'E0010')
    yield case('generic-conflict', 'duet(seq, [false])', 'E0001',
               decl='fn duet[T](xs: []T, ys: []T) -> []T of xs { return xs }')
    yield 'escape', """use iter
use maker
fn wrong(xs: []int, ys: []int, pos: inout Cursor) -> ?[]int of ys {
    return iter.nextAdjacent(maker.borrow(xs), &pos)
}
fn main() {}
""", 'E0303'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def budget(path):
    s = os.statvfs(path)
    if s.f_bavail*s.f_frsize < 3_150_000_000 or s.f_favail < 150_032:
        raise RuntimeError('insufficient space for probes')


def run(wd, exe, text, lib, cc):
    budget(wd)
    (wd / 'main.yv').write_text(text)
    (wd / 'iter.yv').write_text(lib)
    c = wd / 'main.c'
    c.unlink(missing_ok=True)

    def invoke(*cmd):
        return sp.run(cmd, capture_output=True, cwd=wd, timeout=30, env={**os.environ, 'TMPDIR': str(wd)})

    j = invoke(exe, 'check', 'main.yv', '--json')
    plain = invoke(exe, 'check', 'main.yv')
    emit = invoke(exe, 'emit-c', 'main.yv', '-o', 'main.c')
    assert j.returncode == plain.returncode == emit.returncode in (0, 1), (j, plain, emit)
    assert not j.stderr and not plain.stdout and not emit.stdout and plain.stderr == emit.stderr
    answer = json.loads(j.stdout)
    assert answer['source_sha256'] == sha(text.encode())
    rec = dict(check=sha(j.stdout), text=plain.stderr.decode(), code='OK')
    if j.returncode:
        err, = answer['diagnostics']
        assert not c.exists() and err['code'].encode() in plain.stderr
        rec.update(diagnostic=err, code=err['code'], message=err['message'], line=err['line'], column=err['column'])
    else:
        assert c.is_file() and not answer['diagnostics'] and not plain.stderr
        rec.update(c=sha(c.read_bytes()))
        if cc:
            build = invoke(cc, '-std=c17', '-D_GNU_SOURCE', '-fno-strict-aliasing', '-DYV_ALLOC_CHECK',
                           '-O0', '-I' + str(ROOT / 'compiler/runtime'), 'main.c', '-o', 'main', '-lm', '-pthread')
            assert build.returncode == 0, build
            proc = invoke('./main')
            assert not proc.returncode and not proc.stderr, proc
            rec.update(output=proc.stdout.decode())
    return rec


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--scratch', required=True, type=Path)
    parser.add_argument('--migration', action='store_true', help='also gate on every old library success and error')
    parser.add_argument('--cc', help='optional system C compiler for old, inferred, and explicit accepted programs')
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('do not disable assertions')
    old, new, scratch = [p.resolve(strict=True) for p in (args.baseline, args.candidate, args.scratch)]
    budget(scratch)
    lib = sp.check_output(['git', 'show', BASE + ':std/iter.yv'], cwd=ROOT, text=True)
    sig = 'nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int'
    assert lib.count(sig) == 1
    generic = lib.replace(sig, 'nextAdjacent[T](items: []T, pos: inout Cursor) -> ?[]T')
    result = dict(base=BASE, old=sha(old.read_bytes()), new=sha(new.read_bytes()), original=sha(lib.encode()),
                  generic=sha(generic.encode()), controls={}, cases={})
    compiler_errors, old_success_lost, old_error_masked = [], [], []
    with tempfile.TemporaryDirectory(dir=scratch) as out:
        wd = Path(out)
        (wd / 'maker.yv').write_text(MAKER)
        (wd / 'headers.yv').write_text('pub struct maker { xs: Vec[int] }\n')
        (wd / 'other.yv').write_text('pub fn borrow(xs: []int) -> []int of xs { return xs }\n')
        for name, text, want in controls():
            before = run(wd, old, text, lib, None)
            after = run(wd, new, text, lib, None)
            assert before['code'] == want, (name, before)
            if before != after:
                compiler_errors.append(name)
            result['controls'][name] = dict(before=before, after=after)
        for name, text, want in calls():
            explicit = text.replace('nextAdjacent(', 'nextAdjacent[int](', 1)
            anchor = run(wd, old, text, lib, args.cc)
            kept = run(wd, new, text, lib, None)
            # The candidate cannot receive credit for a positive that was already invalid.
            assert anchor['code'] == want, (name, anchor)
            if {k: v for k, v in anchor.items() if k != 'output'} != kept:
                compiler_errors.append(name + '/old-signature')
            prior = run(wd, old, text, generic, None)
            actual = run(wd, new, text, generic, args.cc)
            control = run(wd, new, explicit, generic, args.cc)
            if control['code'] != want or anchor.get('output') != control.get('output'):
                compiler_errors.append(name + '/explicit')
            if prior.get('message') != INFER and prior != {k: v for k, v in actual.items() if k != 'output'}:
                compiler_errors.append(name + '/generic-prior')
            if actual.get('message') == INFER:
                if name in REQUIRED:
                    compiler_errors.append(name + '/not-restored')
                if prior.get('message') != INFER:
                    compiler_errors.append(name + '/new-inference-failure')
                if want == 'OK':
                    old_success_lost.append(name)
                else:
                    old_error_masked.append(name)
            elif actual['code'] != want or anchor.get('output') != actual.get('output'):
                compiler_errors.append(name + '/wrong-result')
            elif want != 'OK' and (anchor['text'] != actual['text'] or anchor['diagnostic'] != actual['diagnostic']):
                compiler_errors.append(name + '/wrong-diagnostic')
            result['cases'][name] = dict(old=anchor, before=prior, inferred=actual, explicit=control)
    assert REQUIRED <= result["cases"].keys()
    result.update(compiler_errors=compiler_errors, old_success_lost=old_success_lost,
                  old_error_masked=old_error_masked, gate='migration' if args.migration else 'compiler')
    print(json.dumps(result, indent=2))
    if compiler_errors or (args.migration and (old_success_lost or old_error_masked)):
        raise SystemExit(1)


if __name__ == '__main__':
    main()

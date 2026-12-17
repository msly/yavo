#!/usr/bin/env python3
"""Independent D31 counterexamples. Nonzero if the one-signature overlay still regresses."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[3]
AUDIT = runpy.run_path(str(ROOT / 'experiments/yv-d30-slice/audit/check.py'))
run, sha = AUDIT['run'], AUDIT['sha']
BASE = 'f683cbc827694ad02bc75efcb80ca7d09202b746'
OLD = 'b6fb6e7f8b4fb13cd39048d890206a2505232792f33d89deafd862b3c23951e1'
OVERLAY = '90cce1734d9644078d8528d8f971613aaf7bd339ee3cc9cc0b0ea594e083002b'

CHOICE = """fn maybe(xs: []int, yes: bool) -> ?[]int of xs {
    println("lhs")
    if yes { return xs }
    return none
}
fn fallback(xs: []int) -> []int of xs {
    println("rhs")
    return xs[1..3]
}"""
OWNER = """struct Table[T] {
    xs: Vec[T]
    fn window(self) -> []T of self {
        println("receiver")
        return self.xs[0..2]
    }
}"""
TWO = 'fn take2[A,B](xs: []A, witness: B) -> []A of xs { return xs }'
MAKER = 'pub fn borrow[T,U](xs: []T) -> []T of xs { return xs }\n'
HEADERS = """pub struct maker {
    fn borrow(xs: []int) -> []int of xs {
        println("static")
        return xs
    }
}
"""
NAMES = 'use maker\nuse headers'
LOAN = 'E0102: a live reference or view still has access to this value'
MISSING = "E0010: unknown function 'missing'"
INFER = 'E0001: ' + AUDIT['INFER']


def windows():
    def case(name, decl, arg, want='2\n', setup='', change=''):
        # The producer starts on a separate line: explicit [int] preserves line/column, not byte offsets.
        return name, decl, f"""{setup}
    if let pair = iter.nextAdjacent(
        {arg},
        &pos
    ) {{
        {change}
        println(pair[1])
    }}""", want

    yield case('present', CHOICE, 'maybe(seq, true) ?? fallback(seq)', 'lhs\n2\n')
    yield case('absent', CHOICE, 'maybe(seq, false) ?? fallback(seq)', 'lhs\nrhs\n3\n')
    yield case('needs-context', '', 'none ?? seq[0..3]')
    yield case('owner', OWNER, 't.window()', 'receiver\n2\n', 'var t = Table[int]{xs:seq}')
    yield case('optional', TWO, 'take2[int, ?int](seq, 1)')
    yield case('string', TWO, 'take2[int, str](seq, "x".toString())')
    yield case('static-before-module', NAMES, 'maker.borrow(seq)', 'static\n2\n')
    yield case('coalesce-loan', CHOICE, 'maybe(seq, true) ?? fallback(seq)', LOAN, change='seq.push(4)')
    yield case('owner-loan', OWNER, 't.window()', LOAN, 'var t = Table[int]{xs:seq}', 't.xs.push(4)')
    yield case('producer-loan', TWO, 'take2[int, ?int](seq, 1)', LOAN, change='seq.push(4)')
    yield case('first-error', CHOICE+'\n'+TWO, 'maybe(seq, missing()) ?? take2[int](seq, true)', MISSING)
    yield case('inner-argument', TWO, 'take2[int, ?int](seq, false)', 'E0001: expected ?int, found bool')


def controls():
    yield 'untyped', '', 'let a = none ?? seq[0..3]', 'E0001: none requires an Optional context'
    yield 'typed', '', 'let a: []int = none ?? seq[0..3]\n    println(a.len())', '3\n'
    yield 'method-value', NAMES, 'let a = maker.borrow(seq)\n    println(a.len())', 'static\n3\n'
    yield 'receiver-query', NAMES, 'println(maker.borrow(seq).len())', INFER
    yield 'bad-application', TWO, 'println(take2[int](seq, true).len())', 'E0001: wrong number of function type arguments'


def source(decl, body):
    return f"""use iter
{decl}
fn main() {{
    var pos = Cursor{{}}
    var seq = [1,2,3]
    {body}
}}
"""


def result(row):
    return row['output'] if row['code'] == 'OK' else row['code'] + ': ' + row['message']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path, help='D30 compiler with the original embedded std/iter')
    parser.add_argument('--scratch', required=True, type=Path)
    parser.add_argument('--candidate', type=Path, help='optional compiler under test (default: D30)')
    parser.add_argument('--cc', default='gcc')
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('assertions required')
    scratch = args.scratch.resolve(strict=True)
    old = args.baseline.resolve(strict=True)
    new = args.candidate.resolve(strict=True) if args.candidate else old
    lib = sp.check_output(['git', 'show', BASE + ':std/iter.yv'], cwd=ROOT, text=True)
    overlay = lib.replace('nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int',
                          'nextAdjacent[T](items: []T, pos: inout Cursor) -> ?[]T')
    assert sha(lib.encode()) == OLD and sha(overlay.encode()) == OVERLAY
    AUDIT['budget'](scratch)
    report = dict(old=sha(old.read_bytes()), new=sha(new.read_bytes()), library=OLD, overlay=OVERLAY,
                  cc=args.cc, controls={}, cases={}, lost=[], masked=[])
    with tempfile.TemporaryDirectory(dir=scratch) as out:
        wd = Path(out)
        (wd/'maker.yv').write_text(MAKER)
        (wd/'headers.yv').write_text(HEADERS)
        for name, decl, body, want in controls():
            row = run(wd, old, source(decl, body), lib, args.cc)
            assert result(row) == want, (name, row)
            report['controls'][name] = row
        for name, decl, body, want in windows():
            v = os.statvfs(wd)
            assert v.f_favail > 150_128 and v.f_bavail*v.f_frsize >= 3_150_000_000
            text = source(decl, body)
            public = text.replace('use iter\n', 'use std/iter\n', 1)
            explicit = text.replace('nextAdjacent(', 'nextAdjacent[int](', 1)
            before = run(wd, old, public, lib, args.cc)
            local = run(wd, old, text, lib, None)
            actual = run(wd, new, text, overlay, args.cc)
            control = run(wd, new, explicit, overlay, args.cc)
            assert result(before) == result(control) == want, (name, before, control)
            assert before['code'] == local['code'] and before['text'] == local['text'] == control['text'], name
            report['cases'][name] = dict(public=before, local=local, inferred=actual, explicit=control)
            if local['code'] == 'OK':
                if result(actual) != want:
                    report['lost'].append(name)
            elif actual['text'] != local['text'] or actual.get('diagnostic') != local['diagnostic']:
                report['masked'].append(name)
    print(json.dumps(report, indent=2))
    if report['lost'] or report['masked']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

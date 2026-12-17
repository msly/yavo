"""D23 public API compile-only probes. The raw token fixtures must never be executed."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def cases():
    # Each case shares the same well-typed prelude. Negative examples bind
    # both a real owner and a real legacy value; no unknown-name shortcuts.
    for name, body in {
        'factory-move': 'var other = x\nlet _ = ownedinput.closeOwned(&other)',
        'legacy-fields': 'var original = Input{token: 0}\noriginal.token = old.token\nlet off = original.offset',
        'legacy-reader': 'let _ = input.readBlock(&old, 4)\nlet _ = input.close(&old)',
        'swap-owners': 'var other = ownedinput.stdinOwned()\nswap(&x, &other)',
        'low-level-token': 'let _ = fs.readInput(0, 4)\nlet _ = fs.closeInput(123)',
    }.items():
        yield name, body, 'ok', ''
    # ^ pins the exact byte of the private field (or the type if omitted).
    for name, body in {
        'forge-literal': 'let bad = OwnedInput{^inner: Input{token: 123}}',
        'forge-module': 'let bad = ownedinput.OwnedInput{^inner: old}',
        'forge-shorthand': 'let inner = old\nlet bad = OwnedInput{^inner}',
        'forge-empty': 'let bad = ^OwnedInput{}',
        'extract': 'let raw = x.^inner',
        'read-token': 'let token = x.^inner.token',
        'write-token': 'x.^inner.token = 123',
        'reset': 'x.^inner = old',
        'borrow': 'let _ = input.close(&x.^inner)',
        'take': 'let raw = take(&x.^inner)',
        'replace': 'let raw = replace(&x.^inner, old)',
        'swap': 'swap(&old, &x.^inner)',
        'tuple': 'let pair = (x, 7)\nlet n = pair.0.^inner.token',
        'vector': 'let items = [x]\nlet n = items[0].^inner.token',
        'raw-close': 'let _ = fs.closeInput(x.^inner.token)',
    }.items():
        yield name, body, 'private', ''
    yield 'generic-access', 'let n = expose[OwnedInput](x)', 'private', (
        'fn expose[T](h: T) -> int { return h.^inner.token }\n')
    for name, body, expected in [
        ('old-close-new', 'let _ = input.close(&x)', 'E0001'),
        ('new-close-old', 'let _ = ownedinput.closeOwned(&old)', 'E0001'),
        ('raw-close-owner', 'let _ = fs.closeInput(x)', 'E0001'),
        ('use-after-move', 'var other = x\nlet _ = ownedinput.closeOwned(&x)', 'E0402'),
        ('clone', 'let clone = x.clone()', 'E0010'),
    ]:
        yield name, body, expected, ''
    yield 'borrow-copy', 'let copy = duplicate(x)', 'E0401', (
        'fn duplicate(h: OwnedInput) -> OwnedInput { return h }\n')
    yield 'overlap', 'pair(&x, &x)', 'E0102', (
        'fn pair(a: inout OwnedInput, b: inout OwnedInput) {}\n')


def run(compiler, source):
    rows = []
    for name, body, expected, helper in cases():
        program = ('use std/{fs, input, ownedinput}\n' + helper + 'fn main() {\n'
                   'var x = ownedinput.stdinOwned()\nvar old = input.stdin()\n' + body + '\n}\n')
        data = program.replace('^', '').encode()
        source.write_bytes(data)
        proc = subprocess.run([compiler, 'check', source.name, '--json'], cwd=source.parent,
                              capture_output=True, timeout=20)
        report = json.loads(proc.stdout)
        errors = report['diagnostics']
        codes = [] if expected == 'ok' else ['E0010' if expected == 'private' else expected]
        ok = (proc.returncode == int(bool(codes)) and not proc.stderr
              and report['source_sha256'] == hashlib.sha256(data).hexdigest()
              and [d['code'] for d in errors] == codes
              and all(d['file'] == source.name for d in errors))
        if ok and expected == 'private':
            pos = len(program[:program.index('^')].encode())
            ok = errors[0]['primary']['start'] == pos and 'private' in errors[0]['message']
        if not ok:
            raise AssertionError((name, expected, proc.returncode, errors, proc.stderr[:500]))
        rows.append([name, expected])
    accepted = sum(expected == 'ok' for _, expected in rows)
    print(json.dumps(dict(accepted=accepted, rejected=len(rows) - accepted,
                          private=sum(expected == 'private' for _, expected in rows), cases=rows)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiler', type=Path)
    parser.add_argument('--scratch', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.scratch, prefix='d23-input-') as scratch:
        run(args.compiler.resolve(strict=True), Path(scratch) / 'boundary.yv')

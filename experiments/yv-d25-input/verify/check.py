"""D24/D25 differential: check --json only. Never execute forged tokens.

python3 -B check.py OLD NEW --scratch DIR
Use OLD --controls-only to validate every baseline independently of D25.
Historical fixtures come directly from the D24 Git objects, even in sparse trees.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[3]
D24 = '3f2b579ab32d923cb6f6bd4c5bec0bf065037c6a'
D23 = 'experiments/yv-d23-input/'
OK = 'ok'


def frozen(path):
    return subprocess.check_output(['git', 'cat-file', 'blob', D24 + ':' + path],
                                   cwd=ROOT).decode('utf-8')


def original_cases():
    # All 17 direct D14/D15 input fixtures, including the nine ownership rejects.
    paths = {
        'yv-d14-stream/native': 'chunks_test lifetime_test stdin_probe',
        'yv-d14-stream/runtime': 'input-text-probe reject-input-clone reject-input-move',
        'yv-d14-stream/verify': 'lifetime',
        'yv-d15-search/lifetime': ('failures input_test reject-alias reject-borrow '
                                   'reject-nested reject-optional reject-sink reject-thread reject-vector'),
        'yv-d15-search/verify': 'offset',
    }
    rejects = {'clone': 'E0010', 'move': 'E0402', 'alias': 'E0102', 'borrow': 'E0401',
               'nested': 'E0010', 'optional': 'U0001', 'sink': 'E0402', 'thread': 'U0001',
               'vector': 'U0001'}
    for folder, names in paths.items():
        for name in names.split():
            path = f'experiments/{folder}/{name}.yv'
            code = rejects[name.split('-')[-1]] if name.startswith('reject-') else OK
            yield path, frozen(path), code, code
    for app in ('base64', 'csv-to-ndjson'):
        path = f'examples/{app}/main.yv'
        yield path, frozen(path), OK, OK

    # Do not "fix" the D23 reproducer in place. Its type name must continue
    # resolving to other.OwnedInput, but its unrelated progress read is private.
    original = frozen(D23 + 'compat/two-imports.yv')
    yield 'two-imports', original.replace('r.offset', 'r.^offset'), OK, 'private:offset'
    yield 'two-imports-control', original.replace('r.offset', '0'), OK, OK
    for path in (D23 + 'verify/owned_test.yv', 'examples/normalize-timestamps/main.yv'):
        yield path, frozen(path).replace('ownedinput', '^ownedinput', 1), OK, 'removed'


def cases():
    yield from original_cases()
    yield 'old-module', 'use std/^ownedinput\nfn main() {}\n', OK, 'removed'
    header = 'use std/{fs, input}\n'

    def program(body, helpers=''):
        return header + helpers + 'fn main() {\nvar x = input.stdin()\n' + body + '\n}\n'

    for name, body in {
        'factory-move': 'var file = input.open("sample.txt") catch _ { return }\nvar y = file\nlet _ = input.close(&y)',
        'swap-owners': 'var y = input.stdin()\nswap(&x, &y)',
        'replace-owner': 'let y = replace(&x, input.stdin())',
        'text-and-close': 'let _ = input.read(&x, 4)\nlet _ = input.readBlock(&x, 4)\nlet _ = input.close(&x)',
        'bytes-and-close': 'let _ = input.readBytes(&x, 1)\nlet _ = input.close(&x)',
        'error-fields': 'let e = InputError{code: "mode".toString(), offset: 7}\nprintln(e.offset + e.osCode)',
        'raw-fs-remains-low-level': 'let id = fs.openInput("sample.txt") catch _ { return }\nlet _ = fs.readInput(id, 1)\nlet _ = fs.closeInput(id)',
    }.items():
        yield name, program(body), OK, OK
    yield 'csv-stream', ('use std/{csv, input}\nfn main() {\nvar r = csv.stdin(64)\n'
                         'let stream: ?Input = take(&r.stream)\nr.stream = stream\n}\n'), OK, OK
    yield 'move-generic', program('var y = relay[Input](x)\nlet _ = input.close(&y)',
                                  'fn relay[T](v: sink T) -> T { return v }\n'), OK, OK

    # Neither release of std/input should export aliases for the removed module.
    for call in ('openOwned("a")', 'stdinOwned()', 'readOwned(&x, 4)',
                 'readBlockOwned(&x, 4)', 'readBytesOwned(&x, 4)', 'closeOwned(&x)'):
        yield 'no-' + call.split('(')[0], program('let _ = input.' + call), 'E0010', 'E0010'
    yield 'no-type-alias', program('let v: input.OwnedInput = x'), 'E0010', 'E0010'
    for name, body, code in [
        ('no-raw-close', 'let _ = fs.closeInput(x)', 'E0001'),
        ('no-default', 'let _ = take(&x)', 'E0405'),
        ('no-explicit-drop', 'x.drop()', 'E0801'),
        ('no-struct-pattern', 'let Input{token} = x', 'E0020'),
    ]:
        yield name, program(body), code, code

    # Mark the exact first diagnostic byte, not just E0010 (which could also
    # mean an unknown name or an ambiguous import). All seven fields matter.
    for field, value, ty in [
        ('token', '1', 'int'), ('offset', '1', 'int'), ('mode', '1', 'int'),
        ('tail', '[]', 'Vec[byte]'), ('bad', 'true', 'bool'), ('eof', 'true', 'bool'),
        ('failed', 'true', 'bool'),
    ]:
        access = 'x.^' + field
        read = access + ('.len()' if field == 'tail' else '')
        expected = 'private:' + field
        yield 'read-' + field, program('let n = ' + read), OK, expected
        yield 'write-' + field, program(access + ' = ' + value), OK, expected
        yield 'borrow-' + field, program('touch(&' + access + ')',
                                         'fn touch(v: inout ' + ty + ') {}\n'), OK, expected

    for name, body in {
        'forge-with-defaults': 'let v = Input{^token: 1}',
        'forge-qualified': 'let v = input.Input{^token: 1}',
        'forge-shorthand': 'let token = 1\nlet v = Input{^token}',
        'forge-all-fields': ('let v = Input{^token: 1, offset: 0, mode: 0, tail: [], '
                             'bad: false, eof: false, failed: false}'),
        'raw-close-token': 'let _ = fs.closeInput(x.^token)',
        'take-token': 'let id = take(&x.^token)',
        'replace-token': 'let id = replace(&x.^token, 1)',
        'swap-token': 'var id = 2\nswap(&id, &x.^token)',
        'tuple-token': 'let pair = (x, 0)\nprintln(pair.0.^token)',
        'vec-token': 'let items = [x]\nprintln(items[0].^token)',
    }.items():
        yield name, program(body), OK, 'private:token'
    # token was already required; the empty literal was never valid.
    yield 'forge-empty', program('let v = ^Input{}'), 'E0018', 'private:token'
    yield 'forge-default-first', program('let v = Input{^offset: 1, token: 0}'), OK, 'private:offset'
    for name, body, helper in [
        ('generic-read', 'println(raw[Input](x))', 'fn raw[T](v: T) -> int { return v.^token }'),
        ('generic-write', 'setId[Input](&x)', 'fn setId[T](v: inout T) { v.^token = 1 }'),
        ('generic-forge', 'let y = make[Input]()', 'fn make[T]() -> T { return T{^token: 1} }'),
    ]:
        yield name, program(body, helper + '\n'), OK, 'private:token'


def check(compiler, entry, data, expect, pos):
    proc = subprocess.run([compiler, 'check', entry.name, '--json'], cwd=entry.parent,
                          capture_output=True, timeout=20)
    report = json.loads(proc.stdout)
    errors = report['diagnostics']
    code = 'E0010' if expect.startswith('private:') else 'U0001' if expect == 'removed' else expect
    if (proc.returncode != int(code != OK) or proc.stderr
            or report['source_sha256'] != sha256(data).hexdigest()
            or [d['code'] for d in errors] != ([] if code == OK else [code])
            or any(d['file'] != entry.name for d in errors)):
        raise AssertionError((expect, proc.returncode, errors, proc.stderr[:300]))
    if pos is not None:
        needle = ('std/ownedinput' if expect == 'removed'
                  else "private field 'Input." + expect.split(':')[1] + "'")
        if errors[0]['primary']['start'] != pos or needle not in errors[0]['message']:
            raise AssertionError((pos, needle, errors))
    return proc.stdout


def run(root, old, new):
    (root / 'other.yv').write_bytes(frozen(D23 + 'compat/other.yv').encode())
    rows = []
    for name, src, before, after in cases():
        try:
            entry = root / ('two-imports.yv' if name.startswith('two-imports') else 'boundary.yv')
            if src.count('^') != int(before != after):
                raise AssertionError('unexpected location marker count')
            pos = len(src[:src.index('^')].encode()) if before != after else None
            data = src.replace('^', '').encode()
            entry.write_bytes(data)
            baseline = check(old, entry, data, before, None)
            row = dict(name=name, before=before, old_sha256=sha256(baseline).hexdigest())
            if new:
                result = check(new, entry, data, after, pos)
                if before == after and result != baseline:
                    raise AssertionError('unchanged diagnostic JSON differs')
                row.update(after=after, new_sha256=sha256(result).hexdigest())
                if before != after:
                    d = json.loads(result)['diagnostics'][0]
                    row.update(line=d['line'], column=d['column'], message=d['message'])
            rows.append(row)
        except Exception as error:
            raise AssertionError(name) from error
    output = dict(base=D24, total=len(rows), old=Counter(r['before'] for r in rows), cases=rows)
    if new:
        output.update(new=Counter(r['after'] for r in rows),
                      byte_identical=sum(r['before'] == r['after'] for r in rows))
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old', type=Path)
    parser.add_argument('new', type=Path, nargs='?')
    parser.add_argument('--controls-only', action='store_true')
    parser.add_argument('--scratch', type=Path, required=True)
    args = parser.parse_args()
    if bool(args.new) == args.controls_only:
        parser.error('provide OLD NEW or OLD --controls-only')
    with tempfile.TemporaryDirectory(prefix='input-diff-', dir=args.scratch) as work:
        print(json.dumps(run(Path(work), args.old.resolve(strict=True),
                             args.new.resolve(strict=True) if args.new else None), indent=2))

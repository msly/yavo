#!/usr/bin/env python3
"""Differential, offline D27/D28 inference oracle. The fixtures are local modules."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from cases import cases

HERE = Path(__file__).resolve().parent


def digest(b):
    return sha256(b).hexdigest()


def exercise(y, wd, name, source, code, expected, host_cc):
    def run(*args):
        p = subprocess.run(args, cwd=wd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        return p.returncode, p.stdout, p.stderr

    entry = 'main.yv'
    (wd / entry).write_bytes(source)
    c, exe = wd / 'out.c', wd / 'out'
    c.unlink(missing_ok=True)
    exe.unlink(missing_ok=True)
    plain = run(y, 'check', entry)
    machine = run(y, 'check', entry, '--json')
    emit = run(y, 'emit-c', entry, '-o', 'out.c')
    j = json.loads(machine[1])
    assert j['source_sha256'] == digest(source) and not machine[2], machine
    info = dict(json_sha256=digest(machine[1]), stderr=plain[2].decode(), code=code or 'accepted')
    if code:
        built = run(y, 'build', entry, '-o', 'out', '--release')
        assert machine[0] == 1 and len(j['diagnostics']) == 1, machine
        d = j['diagnostics'][0]
        assert d['code'] == code and d['file'] == entry, (code, d)
        pretty = f"{entry}:{d['line']}:{d['column']}: {code}: {d['message']}\n".encode()
        assert plain == emit == built == (1, b'', pretty), (plain, emit, built, pretty)
        assert not c.exists() and not exe.exists()
        info['diagnostic'] = d
    else:
        assert machine[0] == 0 and j['diagnostics'] == [] and plain == emit == (0, b'', b''), (plain, machine, emit)
        info['generated_c_sha256'] = digest(c.read_bytes())
        if host_cc:
            built = run('cc', '-std=c17', '-fno-strict-aliasing', '-DYV_ALLOC_CHECK',
                        '-I', HERE.parents[2] / 'compiler/runtime', 'out.c', '-pthread', '-lm', '-o', 'out')
        else:
            built = run(y, 'build', entry, '-o', 'out', '--release')
        assert built == (0, b'', b''), built
        result = run('./out')
        assert result == (0, expected.encode(), b''), (expected, result)
        info.update(stdout=result[1].decode(), stdout_sha256=digest(result[1]))
    return info


def main():
    if not __debug__:
        raise RuntimeError('Run without -O to enable assertions')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('before', type=Path)
    p.add_argument('after', type=Path, nargs='?', help='omit to establish D27 baseline only')
    p.add_argument('--scratch', type=Path, required=True)
    p.add_argument('--cc', action='store_true', help='host cc+YV_ALLOC_CHECK for accepted programs only')
    args = p.parse_args()
    old = args.before.resolve(strict=True)
    new = args.after.resolve(strict=True) if args.after else None
    results = {}
    counts = Counter()
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True)) as tmp:
        wd = Path(tmp)
        for module in ('foo.yv', 'peer.yv', 'effects.yv', 'diag.yv'):
            (wd / module).write_bytes((HERE / module).read_bytes())
        for name, source, before, after, stdout in cases():
            assert name not in results, name
            src = source.encode()
            row = dict(source_sha256=digest(src), source=source)
            try:
                row['before'] = exercise(old, wd, name, src, before, stdout, args.cc)
                if new:
                    row['after'] = exercise(new, wd, name, src, after, stdout, args.cc)
                    if before == after:
                        # Includes primary spans, notes, source hashes, C and runtime bytes.
                        assert row['before'] == row['after'], row
                counts[(before or 'accepted') + (' -> ' + (after or 'accepted') if new else '')] += 1
                results[name] = row
            except Exception as exc:
                raise AssertionError((name, source)) from exc
    if new:
        for stem in ('move', 'borrow'):
            failure = results[stem + '-new']['after']['diagnostic']
            control = results[stem + '-control']['before']['diagnostic']
            assert (failure['code'], failure['message'], failure['line']) == (
                control['code'], control['message'], control['line']), (failure, control)
    print(json.dumps(dict(count=len(results), build='cc+alloc-check' if args.cc else 'yavo build --release',
                          transitions=counts, results=results), indent=2))


if __name__ == '__main__':
    main()

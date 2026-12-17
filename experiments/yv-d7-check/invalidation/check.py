"""D7 import & embedding invalidation tests. Uses no network or Zig."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def run(cwd, *command, status=0):
    p = subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=90)
    if p.returncode != status:
        raise RuntimeError((command, p.returncode, p.stdout[-1200:], p.stderr[-1200:]))
    return p.stdout, p.stderr


def rewrite(path, text):
    st = path.stat()
    assert len(text) == st.st_size
    path.write_bytes(text)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert path.stat().st_mtime_ns == st.st_mtime_ns


def records(directory, names):
    result = []
    for name in names:
        data = (directory / name).read_bytes()
        result.append(dict(path=name, bytes=len(data), sha256=sha256(data).hexdigest()))
    return result


def location(path, source, bad):
    start = source.index(bad)
    line = source[:start].count(b"\n") + 1
    col = len(source[:start].rsplit(b"\n", 1)[-1].decode()) + 1
    return dict(file=path, line=line, column=col, end_line=line, end_column=col + len(bad),
                start=start, end=start + len(bad))


def imports(c, d):
    # A diamond shares 'common'; the back edge closes an import cycle.
    # The entry and left both import std/args. A broken disk copy must not shadow it.
    d.mkdir()
    (d / 'std').mkdir()
    (d / 'std/args.yv').write_bytes(b'$')
    (d / 'main.yv').write_bytes(b'use std/{args, os}\nuse left\nuse right\n'
                                b'fn main() {\n    if args.isHelp(os.args()) { println("help") }\n'
                                b'    println(left.one() + right.two())\n}\n')
    (d / 'left.yv').write_bytes(b'use std/{args, os}\nuse common\n'
                                b'pub fn one() -> int {\n'
                                b'    if args.isHelp(os.args()) { return 0 }\n'
                                b'    return common.foo()\n}\n')
    (d / 'right.yv').write_bytes(b'use common\npub fn two() -> int { return common.foo() }\n')
    p = d / 'common.yv'
    good = 'use left\n// 共同依赖\npub fn foo() -> int { return 17 }\n'.encode()
    p.write_bytes(good)
    signatures = {}
    files = ['main.yv', 'left.yv', 'right.yv', 'common.yv']

    def check(name, code=None, loc=None):
        rc = int(code is not None)
        out, err = run(d, c, 'check', 'main.yv', '--json', status=rc)
        data = json.loads(out)
        assert not err and data['error_count'] == rc
        assert data['sources'] == records(d, files if p.is_file() and not p.is_symlink() else files[:-1])
        plain, text = run(d, c, 'check', 'main.yv', status=rc)
        assert not plain
        if code:
            issue, = data['diagnostics']
            assert issue['code'] == code and issue['primary'] == loc, issue
            prefix = '{file}:{line}:{column}: '.format(**loc) + code + ': '
            assert text.startswith(prefix.encode())
        else:
            assert not text and not data['diagnostics']
        # Exercise emit as well: failures may not create an output.
        target = d / (name + '.c')
        emitted, error = run(d, c, 'emit-c', 'main.yv', '-o', target, status=rc)
        assert not emitted and error == text and target.exists() == (rc == 0)
        generated = target.read_bytes() if not rc else b''
        for flags in ((), ('--json',)):
            combo = d / (name + ('-plain' if not flags else '-json') + '.c')
            response = run(d, c, 'check', 'main.yv', *flags, '--emit-c', combo, status=rc)
            assert response == ((out, err) if flags else (plain, text)), name
            assert combo.exists() == (rc == 0)
            if not rc:
                assert combo.read_bytes() == generated
        signatures[name] = sha256(out + text + generated).hexdigest()
        return generated

    original = check('diamond-cycle')
    for marker, code, bad in [(b'zz', 'E0010', b'zz'), (b'$0', 'E0020', b'$')]:
        edited = good.replace(b'17', marker)
        rewrite(p, edited)
        check(code, code, location('common.yv', edited, bad))
    rewrite(p, good.replace(b'17', b'18'))
    assert original != check('changed-value')
    rewrite(p, good)
    assert original == check('restored')
    p.rename(d / 'saved.yv')
    site = location('left.yv', (d / 'left.yv').read_bytes(), b'common')
    check('missing', 'E0010', site)
    p.symlink_to('saved.yv')
    check('symlink', 'U0001', site)
    return signatures


def embedded(root, compiler, d):
    # All edits and the *one* non-production witness executable live outside the checkout.
    for glob in ('std/*.yv', 'selfhost/*.yv', 'selfhost/bootstrap.py',
                 'selfhost/seed/*', 'tools/seed/embed_std.py', 'tools/seed/seed.py',
                 'compiler/toolchain.lock', 'compiler/runtime/yavo_rt.h'):
        for source in root.glob(glob):
            if source.is_file():
                dest = d / source.relative_to(root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, dest)

    gen = [sys.executable, '-B', 'tools/seed/embed_std.py']
    seed = [sys.executable, '-B', 'tools/seed/seed.py', 'check']
    run(d, *gen, '--check')
    run(d, *seed)
    old = (d / 'selfhost/std_source.yv').read_bytes()
    a, f = d / 'std/args.yv', d / 'std/fmt.yv'
    a0, f0 = a.read_bytes(), f.read_bytes()
    assert a0.count(b'return 0') == 1 and f0.count(b'var place = 1') == 1
    # Type/name error in an uncalled function; separate lexical error in another import.
    a1 = a0.replace(b'return 0', b'return z')
    f1 = f0.replace(b'var place = 1', b'var place = $')
    rewrite(a, a1)
    rewrite(f, f1)
    _, message = run(d, *gen, '--check', status=1)
    assert b'stale embedded standard library' in message
    # Seed integrity alone covers generated source; it is NOT an embedding freshness check.
    run(d, *seed)
    run(d, *gen)
    run(d, *gen, '--check')
    assert old != (d / 'selfhost/std_source.yv').read_bytes()
    state = json.loads(run(d, *seed, status=1)[0])
    assert state['problems'] == ['selfhost/std_source.yv changed since the seed was made']
    (d / 'app.yv').write_bytes(b'use std/{args, os}\nfn main() { println(args.isHelp(os.args())) }\n')
    (d / 'fmtapp.yv').write_bytes(b'use std/fmt\nfn main() { println(fmt.hex(18)) }\n')
    (d / 'independent.yv').write_bytes(b'use std/math\nfn main() { println(math.gcd(10, 5) ?? 0) }\n')
    for app in ('app.yv', 'fmtapp.yv', 'independent.yv'):
        run(d, compiler, 'check', app)
    witness = d / 'witness'
    run(d / 'selfhost', compiler, 'emit-c', 'main.yv', '-o', d / 'witness.c')
    run(d, 'cc', '-std=gnu17', '-O0', '-fno-strict-aliasing', '-DYV_ALLOC_CHECK',
        '-Icompiler/runtime', 'witness.c', '-lm', '-pthread', '-o', witness)
    run(d, witness, 'check', 'independent.yv')
    # Restoring the on-disk module does not repair an already-built broken compiler.
    rewrite(a, a0)
    rewrite(f, f0)
    run(d, *gen)
    assert old == (d / 'selfhost/std_source.yv').read_bytes()
    run(d, *gen, '--check')
    run(d, *seed)
    apos = location('std/args.yv', a1, b'return z')
    apos['column'] += len(b'return ')
    expected = "{file}:{line}:{column}: E0010: unknown local 'z'\n".format(**apos).encode()
    for opts in [(), ('--json',)]:
        # Current selfhost intentionally excludes embedded EOFs from project manifests.
        assert run(d, witness, 'check', 'app.yv', *opts, status=1) == (b'', expected)
    out, err = run(d, witness, 'check', 'fmtapp.yv', '--json', status=1)
    data = json.loads(out)
    issue, = data['diagnostics']
    fpos = location('std/fmt.yv', f1, b'$')
    assert issue['code'] == 'E0020' and issue['primary'] == fpos and not err
    assert data['sources'][-1]['sha256'] == sha256(f1).hexdigest()
    return dict(stale_generator_rejected=True, old_seed_rejected_after_embedding=True,
                restored_source_exact=True, frozen_compiler_unaffected=True,
                nonimported_broken_module_ignored=True, unused_function_rejected=expected.decode().strip(),
                json_lexical_error=issue['primary'], witness_c_sha256=sha256((d / 'witness.c').read_bytes()).hexdigest())


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('run without -O')
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('old', type=Path)
    cli.add_argument('new', type=Path)
    cli.add_argument('--source', type=Path, required=True, help='candidate checkout with a current seed')
    cli.add_argument('--imports-only', action='store_true')
    opt = cli.parse_args()
    old, new = opt.old.resolve(), opt.new.resolve()
    with tempfile.TemporaryDirectory(prefix='d7-imports-') as td:
        d = Path(td)
        if shutil.disk_usage(d).free < 3_200_000_000:
            raise SystemExit('insufficient headroom')
        previous = imports(old, d / 'base')
        current = imports(new, d / 'candidate')
        assert previous == current, (previous, current)
        report = dict(old_sha256=sha256(old.read_bytes()).hexdigest(),
                      new_sha256=sha256(new.read_bytes()).hexdigest(),
                      imports=current)
        if not opt.imports_only:
            report['embedding'] = embedded(opt.source.resolve(), new, d / 'witness-root')
        print(json.dumps(report, indent=2))

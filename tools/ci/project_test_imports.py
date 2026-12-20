#!/usr/bin/env python3
"""Opt-in end-to-end coverage of the native test worker's project layout."""
import argparse
import hashlib
import json
from pathlib import Path
import os
import stat
import subprocess
import sys
import tempfile


def exercise(compiler, root):
    log = []

    def call(args, status, contains=None, from_dir=root, *, env=None):
        run = subprocess.run([compiler, *args], cwd=from_dir, env=env,
                             capture_output=True, text=True, timeout=150)
        assert run.returncode == status, (args, run.returncode, run.stdout, run.stderr)
        if contains is not None:
            assert contains in run.stdout + run.stderr, (args, run.stdout, run.stderr)
        log.append({"args": args, "exit": run.returncode, "stdout": run.stdout, "stderr": run.stderr})
        return run

    def write(name, source):
        destination = root / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(source, encoding="utf-8")

    help_text = call(["test", "--help"], 0, "Imports may use project subdirectories.")
    assert "No symlinks or subdirectory imports" not in help_text.stdout

    write("main_test.yv", "use lib/mathops\nfn main() { assert(mathops.double(21) == 42) }\n")
    write("space name.yv", "use helper\nfn main() { assert(helper.answer() == 42) }\n")
    write("helper.yv", "pub fn answer() -> int { return 42 }\n")
    write("lib/mathops.yv",
          "use lib/deep/scale\npub fn double(n: int) -> int { return scale.times(n) }\n")
    write("lib/deep/scale.yv", "pub fn times(n: int) -> int { return n + n }\n")
    write("lib/deep/ignored_test.yv", "intentionally invalid, never default-discovered\n")
    source = call(["check", "main_test.yv", "--json"], 0, "lib/deep/scale.yv")
    assert "ignored_test.yv" not in source.stdout
    discovered = call(["test", "--json"], 0)
    records = [json.loads(line) for line in discovered.stdout.splitlines()]
    assert len(records) == 2 and records[0]["path"] == "main_test.yv", records
    call(["test", "--json", "--", "space name.yv", "./main_test.yv"], 0)
    call(["test", "--json", "--", "space name.yv", "./space name.yv"], 2, "duplicate")
    for path in ("../main_test.yv", "/main_test.yv", "lib/deep/ignored_test.yv",
                 "C:main_test.yv", "lib\\main_test.yv", "././main_test.yv"):
        call(["test", "--", path], 2, "expected a local .yv basename")
    call(["__test-build", "./lib/deep/ignored_test.yv", "-o", "unused"], 2,
         "invalid test build arguments")
    # A directory argument stays borrowed while later arguments are evaluated.
    write("conflict.yv", '''use std/fs
fn consume(_d: sink fs.Dir) -> str of static { return "lib" }
fn main() {
    let root = fs.openDir(".") catch _ { return }
    let _ = fs.openSubdir(root, consume(root)) catch _ { return }
}
''')
    call(["check", "conflict.yv"], 1, "E0102")
    for expression, expected in (
        ('fn f(d: fs.Dir) -> bool { return d == d }', 'E0501'),
        ('fn f(h: Rc[Heap[fs.Dir]]) { let _ = h.clone() }', 'E0001'),
        ('fn test(_d: fs.Dir) -> bool { return true }\n'
         'fn f(d: sink fs.Dir) { let _ = Heap[int].by((a, b) => test(d) && a < b) }', 'E0001'),
    ):
        write('invalid_dir.yv', 'use std/{fs, collections}\n' + expression + '\nfn main() {}\n')
        call(['check', 'invalid_dir.yv'], 1, expected)
    if sys.platform == 'linux':
        write('lib/sample', '雪')
        (root / 'lib/alias').symlink_to('sample')
        write('directory.yv', r'''use std/fs
fn invalid(e: fs.ReadError) -> bool {
    match e {
        .InvalidPath => return true
        _ => return false
    }
}
fn read() -> String ! fs.ReadError {
    let root = try fs.openDir(".")
    let child = try fs.openSubdir(root, "lib")
    return try fs.readDirText(child, "sample", 3)
}
fn main() {
    let root = fs.openDir("lib") catch _ { panic("open") }
    for _i in 0..128 {
        let text = read() catch _ { panic("read") }
        assert(text == "雪")
        let _ = fs.readDirText(root, "sample", 2) catch _ { continue }
        panic("accepted oversized file")
    }
    for path in ["alias".toString(), "../lib/sample".toString()] {
        let _ = fs.readDirText(root, path, 3) catch _ { continue }
        panic("accepted unconfined path")
    }
    let _ = fs.readDirText(root, "sample\0bad", 3) catch e {
        assert(invalid(e))
        println("directory ok")
        return
    }
    panic("accepted NUL")
}
''')
        call(['run', 'directory.yv'], 0, 'directory ok')
        # More incoming descriptors than the worker may hold must fail
        # before parsing or emitting C. Never consume ordinary stdin.
        import array
        import resource
        import socket
        front = [compiler, '__project-test-front', '0']
        with (root / 'lib/sample').open('rb') as unrelated:
            rejected = subprocess.run(front, cwd=root, stdin=unrelated, capture_output=True, timeout=10)
            assert unrelated.tell() == 0 and rejected.returncode == 1 and not rejected.stdout
        def low_limit():
            resource.setrlimit(resource.RLIMIT_NOFILE, (24, 24))
        sender, reader = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with sender, reader:
            fd = os.open(root, os.O_PATH | os.O_DIRECTORY)
            try:
                sender.sendmsg([b'{}'], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array('i', [fd] * 65))])
            finally:
                os.close(fd)
            sender.shutdown(socket.SHUT_WR)
            rejected = subprocess.run(front, cwd=root, stdin=reader, capture_output=True,
                                      timeout=10, preexec_fn=low_limit)
            assert rejected.returncode == 1 and not rejected.stdout
            assert b'cannot receive project test inputs' in rejected.stderr, rejected.stderr
        log.append({'args': front[1:], 'exit': rejected.returncode, 'control': 'low-fd'})
        write('--project', 'fn main() {}\n')
        call(['check', '--project'], 0)
        write('demo/project.json', json.dumps({
            'version': 1, 'appRoot': 'app', 'tests': [],
            'entries': [{'name': 'report', 'path': 'cmd/count.yv'}],
            'deps': [{'alias': 'shared', 'root': 'vendor/shared'}],
        }))
        files = {'app:cmd/count.yv': 'demo/app/cmd/count.yv', 'app:local.yv': 'demo/app/local.yv',
                 'shared:mathops.yv': 'demo/vendor/shared/mathops.yv',
                 'shared:local.yv': 'demo/vendor/shared/local.yv'}
        write(files['app:cmd/count.yv'], 'use local\nuse deps/shared/mathops\nfn main() { println(local.value() + mathops.answer()) }\n')
        write(files['app:local.yv'], 'pub fn value() -> int { return 17 }\n')
        write(files['shared:mathops.yv'], 'use local\nuse std/json\npub fn answer() -> int { return local.value() }\n')
        write(files['shared:local.yv'], 'pub fn value() -> int { return 25 }\n')
        write('local.yv', 'invalid decoy\n')
        args = ['check', '--project', './demo/project.json', '--entry', 'report', '--json']
        doc = json.loads(call(args, 0).stdout)
        assert doc['file'] == 'app:cmd/count.yv' and doc['error_count'] == 0
        assert {row['path'] for row in doc['sources']} == set(files)
        for row in doc['sources']:
            data = (root / files[row['path']]).read_bytes()
            assert row['bytes'] == len(data) and row['sha256'] == hashlib.sha256(data).hexdigest()
        project_tests = ['test', '--project', 'demo/project.json', '--json', '--timeout-ms', '500']
        call(project_tests, 2)
        manifest = json.loads((root / 'demo/project.json').read_text())
        manifest['tests'] = [{'path': 'tests/' + name + '.yv'} for name in ('pass', 'bad', 'hang')]
        write('demo/project.json', json.dumps(manifest))
        write('demo/app/tests/bad.yv', 'use deps/shared/broken\nfn main() { println(broken.value()) }\n')
        write('demo/vendor/shared/broken.yv', 'pub fn value() -> int { return true }\n')
        write('demo/app/tests/hang.yv', 'fn main() { while true {} }\n')
        write('demo/app/tests/pass.yv', (root / files['app:cmd/count.yv']).read_text())
        batch = call(project_tests, 1)
        rows = [json.loads(line) for line in batch.stdout.splitlines()]
        assert len(rows) == 4 and all(row['schema'] == 'yavo-test/v1' for row in rows), rows
        assert [row['path'] for row in rows[:-1]] == ['app:tests/' + n + '.yv' for n in ('bad', 'hang', 'pass')]
        assert [row['status'] for row in rows[:-1]] == ['compile_fail', 'timeout', 'pass'], rows
        assert 'shared:broken.yv' in rows[0]['stderr'] and rows[0]['stdout'] == ''
        assert rows[1]['stage'] == 'run' and rows[2]['stdout'] == '42\n'
        assert rows[3] == dict(schema='yavo-test/v1', event='summary', total=3, passed=1, failed=2)
        run_args = ['run', *args[1:-1]]
        assert call(run_args, 0).stdout == '42\n'
        build_args = ['build', *args[1:-1], '-o']
        call([*build_args, '../outside'], 2)
        (root / 'bin').mkdir()
        output = root / 'bin/report'
        assert call([*build_args, 'bin/report'], 0).stdout == ''
        assert stat.S_IMODE(output.stat().st_mode) == 0o700
        assert subprocess.check_output([output], cwd=root, timeout=15) == b'42\n'
        original = output.read_bytes()
        call([*build_args, 'bin/report'], 3, 'cannot publish')
        assert output.read_bytes() == original
        link = root / 'bin/dangling'
        link.symlink_to('absent')
        call([*build_args, 'bin/dangling'], 3, 'cannot publish')
        assert link.is_symlink() and not link.exists()

        # A private backend fixture makes races deterministic without sleeps.
        from selfhost_driver import host_key, lock_version
        tool = f'home/toolchains/zig-{host_key()}-{lock_version()}/zig'
        write(tool, '''#!/bin/sh
set -eu
while [ "$1" != -o ]; do shift; done
out=$2
case "$PROBE" in
  race) ln demo/app/local.yv bin/race ;;
  swap) mv bin pinned; mkdir bin ;;
  cleanup) touch "${out%/*}/unexpected" ;;
  fail) exit 12 ;;
esac
cp /bin/true "$out"
''')
        (root / tool).chmod(0o700)
        scratch = root / 'scratch'
        scratch.mkdir()
        source = root / files['app:local.yv']
        before = source.read_bytes()
        for mode, status in [('fail', 4), ('race', 3), ('swap', 0), ('cleanup', 4)]:
            env = dict(os.environ, YAVO_HOME=str(root / 'home'), TMPDIR=str(scratch), PROBE=mode)
            result = call([*build_args, 'bin/' + mode], status, env=env)
            if mode == 'cleanup':
                assert 'published' in result.stderr and 'cleanup failed' in result.stderr
                assert (root / 'bin/cleanup').read_bytes() == Path('/bin/true').read_bytes()
                assert len(list(scratch.glob('*/unexpected'))) == 1
            else:
                assert not list(scratch.iterdir())
            if mode == 'fail':
                assert not (root / 'bin/fail').exists()
            if mode == 'race':
                assert (root / 'bin/race').samefile(source) and source.read_bytes() == before
                (root / 'bin/race').unlink()  # restore the single-link input for later tests
            if mode == 'swap':
                assert not list((root / 'bin').iterdir())
                assert (root / 'pinned/swap').read_bytes() == Path('/bin/true').read_bytes()
        write('caller.txt', 'caller')
        write(files['app:cmd/count.yv'], '''use std/{os, fs}
use local
use deps/shared/mathops
fn main() {
    let args = os.args()
    assert(args.len() == 5)
    assert(args[1] == "" && args[2] == "a b" && args[3] == "--json" && args[4] == "--")
    let cwd = fs.readText("caller.txt") catch _ { panic("wrong cwd") }
    assert(cwd == "caller")
    println(local.value() + mathops.answer())
    os.exit(23)
}
''')
        assert call([*run_args, '--', '', 'a b', '--json', '--'], 23).stdout == '42\n'
        call([*run_args, '-o', 'caller.txt'], 2)
        assert (root / 'caller.txt').read_text() == 'caller'
        write(files['shared:local.yv'], 'pub fn value() -> int { return true }\n')
        assert 'shared:local.yv' in call(run_args, 1).stderr
        assert 'shared:local.yv' in call([*build_args, 'bin/failed'], 1).stderr
        assert not (root / 'bin/failed').exists()
        doc = json.loads(call(args, 1).stdout)
        assert doc['file'] == 'app:cmd/count.yv' and doc['diagnostics'][0]['primary']['file'] == 'shared:local.yv'
        (root / files['app:cmd/count.yv']).rename(root / 'saved.yv')
        for argv, status, phase in ((args, 1, 'source'), (args[:4] + ['missing', '--json'], 3, 'manifest'),
                                    (['check', '--project', '--json'], 2, 'arguments')):
            doc = json.loads(call(argv, status).stdout)
            assert doc['schema'] == 'yavo-project-check/p0' and doc['phase'] == phase
            assert 'source_sha256' not in doc and 'sources' not in doc
    if os.name != "nt" and os.geteuid() != 0:
        # Explicit selection needs search permission, not enumeration. Check
        # each case independently to pinpoint the first newly denied access.
        for directory in (root, root / "lib", root / "lib/deep"):
            mode = directory.stat().st_mode & 0o777
            directory.chmod(0o111)
            try:
                try:
                    os.listdir(directory)
                except PermissionError:
                    pass
                else:
                    raise AssertionError("search-only fixture is still listable")
                call(["test", "--json", "--", "./main_test.yv"], 0)
            finally:
                directory.chmod(mode)
    elif os.name != "nt":
        log.append({"skipped": "search-only directories require an unprivileged user"})

    write("broken.yv", "use lib/mathops\nfn main() { assert(mathops.double(21) == 42) }\n")
    write("lib/mathops.yv", "use lib/deep/missing\npub fn double(n: int) -> int { return n }\n")
    call(["check", "broken.yv"], 1, "lib/mathops.yv:1:14: E0010")
    call(["test", "--", "broken.yv"], 1, "lib/mathops.yv:1:14: E0010")
    write("lib/mathops.yv", "use lib/deep/scale\npub fn double(n: int) -> int { return scale.times(n) }\n")
    write("lib/deep/scale.yv", "pub fn times(n: int) -> int { return never_declared }\n")
    call(["check", "broken.yv"], 1, "lib/deep/scale.yv:1:38: E0010")
    call(["test", "--", "broken.yv"], 1, "lib/deep/scale.yv:1:38: E0010")
    if os.name != "nt":
        write("outside/scale.yv", "pub fn times(n: int) -> int { return n + n }\n")
        (root / "lib/deep/scale.yv").unlink()
        (root / "lib/deep/scale.yv").symlink_to(root / "outside/scale.yv")
        call(["test", "--", "broken.yv"], 1, "lib/mathops.yv:1:14: E0010")
        (root / "lib/deep/scale.yv").unlink()
        (root / "lib/deep").rename(root / "real-deep")
        (root / "lib/deep").symlink_to(root / "outside", target_is_directory=True)
        call(["test", "--", "broken.yv"], 1, "lib/mathops.yv:1:14: E0010")
        (root / "lib/deep").unlink()
        (root / "real-deep").rename(root / "lib/deep")
        os.mkfifo(root / "lib/deep/scale.yv")
        call(["test", "--", "broken.yv"], 1, "lib/mathops.yv:1:14: E0010")
        (root / "linked.yv").symlink_to(root / "main_test.yv")
        call(["test", "--", "linked.yv"], 2, "expected regular test file")
    else:
        # A local NTFS junction (different from a symbolic link) can be made
        # as an ordinary user; fail rather than silently skipping the control.
        write("junction-target/scale.yv", "pub fn times(n: int) -> int { return n + n }\n")
        (root / "lib/deep").rename(root / "real-deep")
        junction = root / "lib/deep"
        try:
            create = subprocess.run([os.environ.get("ComSpec", "cmd.exe"), "/d", "/c",
                                     "mklink", "/J", r"lib\deep", str(root / "junction-target")],
                                    cwd=root, capture_output=True, text=True, timeout=30)
            assert create.returncode == 0, (create.stdout, create.stderr)
            assert junction.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
            call(["check", "broken.yv"], 0)
            attempt = call(["test", "--json", "--", "broken.yv"], 1, "E0010")
            row = json.loads(attempt.stdout.splitlines()[0])
            assert row["status"] == "compile_fail" and ":1:14: E0010" in row["stderr"], row
        finally:
            if junction.exists():
                os.rmdir(junction)
            (root / "real-deep").rename(junction)
    return log


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yavo-project imports-") as directory:
        records = exercise(args.compiler.resolve(), Path(directory))
    if args.receipt:
        args.receipt.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    passed = sum("exit" in row for row in records)
    print(f"{passed} project test checks passed")
    for row in records:
        if "skipped" in row:
            print(f"SKIP: {row['skipped']}")


if __name__ == "__main__":
    main()

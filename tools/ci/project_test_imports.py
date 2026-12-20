#!/usr/bin/env python3
"""Opt-in end-to-end coverage of the native test worker's project layout."""
import argparse
import json
from pathlib import Path
import os
import stat
import subprocess
import tempfile


def exercise(compiler, root):
    log = []

    def call(args, status, contains=None, from_dir=root):
        run = subprocess.run([compiler, *args], cwd=from_dir,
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

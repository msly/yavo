#!/usr/bin/env python3
"""Opt-in end-to-end coverage of the native test worker's project layout."""
import argparse
import json
from pathlib import Path
import os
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
    print(f"{len(records)} project test checks passed")


if __name__ == "__main__":
    main()

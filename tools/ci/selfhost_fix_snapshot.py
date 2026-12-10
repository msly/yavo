#!/usr/bin/env python3
"""Drive guarded replacement across real, deterministically changed source snapshots."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

import selfhost_driver as driver
from selfhost_fix_snapshot_evidence import EXCERPT, original_suite, replay_snapshot_evidence


FIXTURE = driver.ROOT / "selfhost/tests/fix89/snapshot.yv"
THREAD_FIXTURE = FIXTURE.with_name("concurrent_replace.c")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def posix_threaded(root):
    # The C fixture interposes only rename, leaving the runtime's checks and
    # locking intact. This guarantees contention after the last source recheck.
    helper = root / "threaded-replace"
    zig = driver.installed_zig(driver.lock_version())
    subprocess.run([zig, "cc", "-std=c17", "-O2", "-pthread", "-I", driver.ROOT / "compiler/runtime",
                    THREAD_FIXTURE, "-o", helper], check=True, timeout=300)
    source = root / "thread source"
    for _ in range(16):
        source.write_bytes(b"initial")
        subprocess.run([helper, source], cwd=root, check=True, timeout=20)
        require(source.read_bytes() == b"first", "competing thread replaced the winning publication")
        require(not list(root.glob(".yavo-fix-*")), "concurrent replacement left temporary files")


def suite(compiler, root):
    if os.name == "posix":
        posix_threaded(root)
    helper = root / ("snapshot" + compiler.suffix)
    subprocess.run([compiler, "build", FIXTURE, "-o", helper], cwd=root, check=True, timeout=300)
    target = root / "源码.yv"
    same = root / "same"
    other = root / "other"
    original = "前\x00後\r\n".encode()
    replacement = "完\x00成\n".encode()
    target.write_bytes(original)
    same.write_bytes(original)
    other.write_bytes(replacement)
    expected_files = set(root.iterdir())

    def invoke(*args):
        return subprocess.run([helper, *args], cwd=root, capture_output=True, timeout=30)

    def stamp():
        proc = invoke("stamp", target)
        require(proc.returncode == 0 and not proc.stderr and proc.stdout, "failed to read regular file stamp")
        return proc.stdout.decode()

    def replace(token, before=same, after=other):
        return invoke("replace", target, token, before, after).returncode

    def refused(token, expected, before=same):
        require(replace(token, before) == 4, "stale or mismatched source was accepted")
        require(target.read_bytes() == expected and set(root.iterdir()) == expected_files, "failure wrote or leaked a file")

    token = stamp()
    refused(token, original, before=other)         # Current stamp with the wrong expected bytes.
    refused("invalid", original)
    changed = b"." * len(original)
    original_mtime = target.stat().st_mtime_ns
    target.write_bytes(changed)
    os.utime(target, ns=(target.stat().st_atime_ns, original_mtime))
    refused(token, changed)                       # Same length and mtime, changed bytes.
    target.write_bytes(original)
    token = stamp()
    twin = root / "new inode"
    twin.write_bytes(original)
    os.utime(twin, ns=(target.stat().st_atime_ns, target.stat().st_mtime_ns))
    os.replace(twin, target)
    refused(token, original)                      # New identity with the same bytes, length and mtime.

    if os.name == "posix":
        token = stamp()
        mode = stat.S_IMODE(target.stat().st_mode)
        target.chmod(mode ^ stat.S_IXUSR)
        try:
            refused(token, original)
        finally:
            target.chmod(mode)

    token = stamp()
    # Two publishers start with the same saved bytes and identity. Only one may succeed.
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(replace, (token, token)))
    require(sorted(results) == [0, 4] and target.read_bytes() == replacement, "lost concurrent publication")
    refused(token, replacement)
    require(set(root.iterdir()) == expected_files, "temporary files left behind")
    require(invoke("stamp", root).returncode == 2 and invoke("stamp", root / "missing").returncode == 2,
            "stamp accepted a non-regular or missing file")
    print(f"{compiler}: guarded source replacement passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", nargs="*")
    parser.add_argument("--verify-output", type=Path)
    parser.add_argument("--original-candidate", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.verify_output:
        receipt = json.loads((args.verify_output / "receipt.json").read_bytes())
        result = replay_snapshot_evidence(receipt)
        driver.save(args.verify_output / "snapshot-verification.json", result)
        print(json.dumps(result))
        return
    if args.original_candidate:
        require(args.output is not None, "original candidate needs --output")
        args.output.mkdir(parents=True, exist_ok=True)
        binary = args.original_candidate.resolve()
        work = Path(tempfile.mkdtemp(prefix="attempt-", dir=args.output)).resolve()
        import csv_support
        receipt = {"schema": "yavo-selfhost-fix/1", "status": "preliminary_passed", "formal": False,
                   "producers": {"candidate": csv_support.identity(binary)},
                   "snapshot_evidence": {"candidate": original_suite(binary, work, "candidate")}}
        driver.save(args.output / "receipt.json", receipt)
        print(json.dumps(replay_snapshot_evidence(receipt)))
        return
    for name in args.compiler:
        with tempfile.TemporaryDirectory(prefix="yavo-fix-stamp-") as tmp:
            suite(Path(name).resolve(), Path(tmp).resolve())


if __name__ == "__main__":
    main()

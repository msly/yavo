#!/usr/bin/env python3
"""Build a native Yavo bundle; only an explicit trial may reuse an old binary."""
from __future__ import annotations

import argparse
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import json

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/seed"))
import seed

HOSTS = {"x86_64-linux": "linux-x64", "aarch64-macos": "macos-arm64", "x86_64-windows": "windows-x64"}
VERSION = re.compile(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?")
GUIDE = Path(__file__).with_name("AGENTS.md")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def source_revision(tag):
    sha = git("rev-parse", "HEAD")
    require(re.fullmatch("[0-9a-f]{40}", sha), "expected full source SHA")
    require(not git("status", "--porcelain", "--untracked-files=all"), "release build requires a clean checkout")
    if tag:
        require(VERSION.fullmatch(tag), "expected vMAJOR.MINOR.PATCH[-prerelease]")
        require(git("rev-parse", "--verify", "refs/tags/" + tag + "^{commit}") == sha,
                "tag does not identify this checkout")
    return sha


def require_linux_x64_baseline(steps):
    required = {"build-s0-from-seed", "build-s1", "build-s2"}
    builds = [step for step in steps if step["label"] in required]
    require(len(builds) == len(required) and {step["label"] for step in builds} == required
            and all(step["exit_code"] == 0 and not step["timed_out"]
                    and [arg for arg in step["argv"] if arg.startswith(("-mcpu", "-march"))]
                    == ["-mcpu=baseline"] for step in builds),
            "Linux x64 release requires all seed stages to use -mcpu=baseline")


def payload(folder, trial, host, version, revision):
    binary = folder / ("yavo" + seed.EXE)
    receipt = json.loads((folder / "receipt.json").read_bytes())
    require(receipt["schema"] == "yavo-seed-build/1" and receipt["passed"] is True, "failed seed build")
    require(receipt["host"]["key"] == host, "seed host mismatch")
    require(receipt["s1_sha256"] == receipt["s2_sha256"] == seed.sha256_file(binary),
            "compiler differs from seed receipt")
    require(receipt["c1"]["sha256"] == receipt["c2"]["sha256"] == seed.sha256_file(seed.SEED_C),
            "compiler did not reproduce this seed")
    for check in ("c1_equals_c2", "s1_equals_s2", "s1_run_hello", "driver_built_compiler_reproduces_c1"):
        require(receipt["checks"].get(check) is True, "missing seed check: " + check)
    if not trial:
        require(receipt["bootstrapped_from"] == "committed seed" and receipt["seed_current"] is True
                and receipt["seed_check"]["current"] is True, "fresh seed required")
        if host == "x86_64-linux":
            require_linux_x64_baseline(receipt.get("steps", []))
    zig_version, locks = seed.parse_lock(seed.LOCK.read_text(encoding="utf-8"))
    url, archive_hash = locks[host]
    archive = "zig-" + host + "-" + zig_version + (".zip" if seed.EXE else ".tar.xz")
    require(url == f"https://ziglang.org/download/{zig_version}/{archive}"
            and re.fullmatch("[0-9a-f]{64}", archive_hash), "invalid Zig pin")
    zig = seed.zig_location(seed.yavo_home(), zig_version)
    require(receipt["zig"]["version"] == zig_version and receipt["zig"]["sha256"] == seed.sha256_file(zig),
            "wrong Zig installation")
    runtime = seed.sha256_file(seed.RUNTIME_HEADER)[:12]
    require(subprocess.check_output([binary, "--version"], timeout=15).decode().strip() ==
            f"yavo-selfhost (self-hosted compiler; zig {zig_version}; runtime {runtime})", "binary identity")
    script = "install.ps1" if seed.EXE else "install.sh"
    metadata = (f"format=yavo-native-1\nversion={version}\nhost={host}\ncommit={revision}\n"
                f"zig_version={zig_version}\nzig_binary_sha256={receipt['zig']['sha256']}\n")
    files = {binary.name: binary.read_bytes(), script: (ROOT / script).read_bytes(),
             "hello.yv": Path(__file__).with_name("hello.yv").read_bytes(), "VERSION": metadata.encode(),
             "AGENTS.md": GUIDE.read_bytes(),
             "toolchain.lock": seed.LOCK.read_bytes(), "LICENSE": (ROOT / "LICENSE").read_bytes()}
    files["SHA256SUMS"] = "".join(f"{seed.sha256_bytes(data)}  {name}\n"
                                  for name, data in sorted(files.items())).encode()
    return files


def archive(files, output, stem, windows):
    output.mkdir(parents=True, exist_ok=True)
    target = output / (stem + (".zip" if windows else ".tar.gz"))
    checksum = target.with_name(target.name + ".sha256")
    require(not checksum.exists() and not target.exists(), "will not overwrite an existing bundle")
    if windows:
        with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
            for name, data in files.items():
                bundle.writestr(stem + "/" + name, data)
    else:
        with tarfile.open(target, "x:gz") as bundle:
            for name, data in files.items():
                entry = tarfile.TarInfo(stem + "/" + name)
                entry.size = len(data)
                entry.mode = 0o755 if name in ("yavo", "install.sh") else 0o644
                bundle.addfile(entry, io.BytesIO(data))
    with checksum.open("x", encoding="ascii", newline="\n") as file:
        file.write(seed.sha256_file(target) + "  " + target.name + "\n")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/release")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tag", help="fresh build at a checked-out vMAJOR.MINOR.PATCH tag")
    mode.add_argument("--trial", type=Path, help="existing local seed directory; never emits a release")
    args = parser.parse_args()
    host = seed.host_key()
    require(host in HOSTS, "unsupported release host")
    with tempfile.TemporaryDirectory(prefix="yavo-release-") as temp:
        if args.trial:
            folder = args.trial.resolve()
            revision = "unverified"
            version = "trial-" + seed.sha256_file(folder / ("yavo" + seed.EXE))[:12]
        else:
            revision = source_revision(args.tag)
            version = args.tag or "snapshot-" + revision[:12]
            folder = Path(temp) / "seed"
            subprocess.run([sys.executable, "-B", ROOT / "tools/seed/seed.py", "build",
                            "--require-current", "--output", folder], cwd=ROOT, check=True)
        files = payload(folder, bool(args.trial), host, version, revision)
        if not args.trial:
            require(source_revision(args.tag) == revision, "checkout changed during the build")
        target = archive(files, args.output, "yavo-" + version + "-" + HOSTS[host], bool(seed.EXE))
        print(target.name, seed.sha256_file(target))


if __name__ == "__main__":
    main()

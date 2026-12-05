#!/usr/bin/env python3
"""Exercise sanitizer qualification with two explicitly substituted Linux C drivers.

Both drivers compile real programs. One deliberately discards sanitizer flags,
the other forwards them to the host compiler. Neither is pinned-Zig evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILES = {"address-undefined": ["address", "undefined"], "thread": ["thread"]}


def require(value, message):
    if not value:
        raise ValueError(message)


def unique_members(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate report member")
    return obj


def digest(path):
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def install_adapter(home, cc, version, drop_flags):
    host = platform.machine() + "-linux"
    zig = home / "toolchains" / f"zig-{host}-{version}" / "zig"
    zig.parent.mkdir(parents=True)
    zig.write_text(f"""#!{sys.executable}
import os, sys
if sys.argv[1:] == ["version"]:
    print({version!r})
    sys.exit(0)
if sys.argv[1:2] != ["cc"]:
    sys.exit(2)
args = sys.argv[2:]
index = args.index("-target")
del args[index:index+2]
if {drop_flags!r}:
    args = [arg for arg in args if not arg.startswith("-fsanitize=")]
os.execv({cc!r}, [{cc!r}, *args, "-no-pie", "-pthread", "-lm"])
""", encoding="utf-8")
    zig.chmod(0o755)


def fixture(compiler, directory, cc, version, drop_flags):
    home = directory / "home"
    install_adapter(home, cc, version, drop_flags)
    source = directory / "sanitizer-input.yv"
    source.write_text('fn main() { println("checked") }\n', encoding="utf-8")
    expected = directory / "expected.bin"
    expected.write_bytes(b"checked\n")
    env = dict(os.environ, YAVO_HOME=str(home))
    env.pop("YAVO_CC", None)
    run = subprocess.run(
        [compiler, "verify", source, "--output-dir", directory / "reports",
         "--sanitize", "--expect-stdout", expected, "--json"],
        env=env, capture_output=True, timeout=180,
    )
    require(run.returncode == 5, f"verify exit {run.returncode}: {run.stderr!r}, {run.stdout[-1500:]!r}")
    report = json.loads(run.stdout, object_pairs_hook=unique_members)
    checks = {entry["id"]: entry for entry in report["checks"]}
    require(checks["toolchain"]["status"] == checks["build"]["status"] == checks["tests"]["status"] == "passed",
            "the fixture did not reach instrumentation qualification")
    summary = {}
    for name, tools in PROFILES.items():
        check = checks[name]
        require(check["required"] and check["tools"] == tools, f"{name} profile changed")
        completed = []
        probes = check.get("capability_probes", [])
        if drop_flags or check.get("probe_run", {}).get("status") == "passed":
            require([p["tool"] for p in probes] == tools, f"{name} missing individual negative controls")
        for probe in probes:
            require(probe["source_sha256"] == digest(probe["source_path"]), "negative-probe source hash")
            outcome = probe.get("run", {})
            if probe["status"] == "passed":
                require(outcome["expected_defect_detected"] and not outcome["success"] and not outcome["timed_out"],
                        "negative control passed without nonzero termination")
                require(outcome["artifact"] == probe["build"]["artifact"] == digest(outcome["artifact_path"]),
                        "negative control executed a different artifact")
                require(probe["issue"] in outcome["stderr"] and not outcome["stderr_truncated"],
                        "diagnostic does not identify the defect")
                completed.append(probe["tool"])
        require(completed == check.get("demonstrated_tools", []), "per-tool verdicts disagree with summary")
        if drop_flags:
            require(all(p["build"]["status"] == "passed" and p["run"]["expected_defect_detected"] is False
                        and p["status"] == "unsupported" for p in probes),
                    "discarded instrumentation was credited or its negative control did not run")
        if completed != tools:
            require(check["status"] == "unsupported" and "build" not in check,
                    "application qualified without complete instrumentation")
        else:
            require(check["status"] == "passed" and check["stdout_matches"] and check["artifact_unchanged"],
                    "instrumented application did not meet the same output assertion")
            require(check["artifact"] == digest(check["artifact_path"]) and check["artifact"] != checks["build"]["artifact"],
                    "sanitizer verdict does not bind a separate application binary")
        summary[name] = {"status": check["status"], "demonstrated": completed}
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--cc", default="gcc")
    parser.add_argument("--require", nargs="+", choices=["address", "undefined", "thread"], default=[],
                        help="fail if the host runtime cannot demonstrate the named tool")
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("these controlled compiler adapters require Linux")
    cc = shutil.which(args.cc)
    if not cc:
        parser.error(f"C compiler not found: {args.cc}")
    version = re.search(r"^zig_version = (\S+)$", (ROOT / "compiler/toolchain.lock").read_text(), re.M).group(1)
    with tempfile.TemporaryDirectory(prefix="yavo-sanitizer-controls-") as work:
        directory = Path(work)
        observed = {}
        for mode in ("drop-flags", "host-compiler"):
            root = directory / mode
            root.mkdir()
            observed[mode] = fixture(args.compiler.resolve(), root, cc, version, mode == "drop-flags")
        demonstrated = {tool for p in observed["host-compiler"].values() for tool in p["demonstrated"]}
        print(json.dumps(observed, indent=2))
        require(set(args.require) <= demonstrated, f"missing required host instrumentation: {set(args.require)-demonstrated}")


if __name__ == "__main__":
    main()

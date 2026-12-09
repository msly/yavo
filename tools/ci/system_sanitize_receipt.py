#!/usr/bin/env python3
"""Replay system runtime sanitizer qualification against both qualified frontends."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
import system_sanitize as gate
from csv_receipt import artifact, command, require, verify_package

support = gate.support
ROOT = support.ROOT
DEFAULT = ROOT / "compiler/target/ci/system-sanitize"
OVERRIDES = {"ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:abort_on_error=0",
             "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "LC_ALL": "C",
             "YAVO_NO_CACHE": "1"}
RUNTIME_OUT = b"probe-stdout\nargv-ok\nsystem-runtime-ok\n"
RUNTIME_ERR = b"probe-stderr\nprobe-stdout\nprobe-stderr\n"


def verify(output, bootstrap_output, archive):
    bound = {}
    bootstrap, stages, upstream, environment = gate.qualified_producers(bootstrap_output, bound)
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and (work / "receipt.json").read_bytes() == raw, "system attempt identity")
    require(report["schema"] == "yavo-system-sanitizers/1" and report["status"] == "passed"
            and report["formal"] is True and report["reference_mode"] == "frozen-fixtures"
            and report["required"] is True and report["bootstrap_receipt_sha256"] == upstream["receipt_sha256"]
            and report["source_free_before"] == report["source_free_after"] == environment
            and report["producers"] == {k: support.identity(v) for k, v in stages.items()},
            "system qualified producers")
    require(all(support.digest(p) == sha for p, sha in report["bound_inputs"].items())
            and all(report["bound_inputs"].get(p) == sha for p, sha in bound.items())
            and report["inputs_unchanged"] is True, "system inputs")
    cc = Path(shutil.which("gcc")).resolve()
    require(all(report["compiler"].get(k) == v for k, v in support.identity(cc).items())
            and report["flags"] == gate.sanitizer.FLAGS
            and report["environment_overrides"] == OVERRIDES, "system GCC and instrumentation")
    logs = work / "commands"

    def raw_command(label, row, argv, cwd=work, code=0, frontend=False):
        return command(support, row, logs / label, argv, cwd,
                       dict(OVERRIDES, PATH="") if frontend else OVERRIDES, code)

    version, _ = raw_command("gcc-version", report["compiler"]["version_command"], [cc, "--version"])
    require(version.decode().splitlines()[0] == report["compiler"]["version"], "system GCC version")
    libraries = report["compiler"]["libraries"]
    require(set(libraries) == {"libasan.so", "libubsan.so", "libc.so.6", "libgcc_s.so.1"}, "system libraries")
    for name, identity in libraries.items():
        label = "locate-" + name
        row = json.loads((logs / label / "command.json").read_bytes())
        out, _ = raw_command(label, row, [cc, "-print-file-name=" + name])
        artifact(support, identity, Path(out.decode().strip()).resolve())
    cases = gate.select_cases(bootstrap)
    labels = [role + "-" + c["id"] for role in stages for c in cases]
    builds, runs = report["builds"], report["runs"]
    require([r["id"] for r in builds] == ["control-build", "helper-build", "runtime-build"] + [v + "-build" for v in labels]
            and [r["id"] for r in runs] == ["system-runtime"] + labels
            and all(r["passed"] is True for r in builds + runs)
            and report["complete_inventory"] is True
            and report["interface_executions"] == 2 * len(cases)
            and report["execution_count"] == 1 + 2 * len(cases), "system execution inventory")
    by_build = {r["id"]: r for r in builds}
    by_run = {r["id"]: r for r in runs}
    flags = gate.sanitizer.FLAGS
    runtime = ROOT / "compiler/runtime"

    def build(label, argv, binary):
        row = by_build[label]
        raw_command(label, row["command"], argv)
        artifact(support, row["binary"], binary)

    control = work / "capability.c"
    require(control.read_bytes() == gate.sanitizer.CONTROL.encode(), "system capability source")
    cap = work / "capability"
    build("control-build", [cc, *flags, control, "-lm", "-o", cap], cap)
    require([r["id"] for r in report["controls"]] == ["clean", "address", "undefined"], "system control inventory")
    for row, arg, marker in zip(report["controls"], (None, "a", "u"),
                               (None, b"AddressSanitizer: heap-use-after-free", b"runtime error: signed integer overflow")):
        code = row["command"]["exit_code"]
        out, err = raw_command("control-" + row["id"], row["command"], [cap] + ([arg] if arg else []), code=code)
        require(row["passed"] is True and (code == 0 and out == b"9\n" and not err if arg is None else
                                           code > 0 and marker in err), "system capability " + row["id"])
    probe = ROOT / "tools/ci/system_runtime_probe.c"
    artifact(support, report["probe"], probe)
    helper, binary = work / "native child 汉", work / "system-runtime"
    build("helper-build", [cc, "-std=c17", "-O0", "-DYV_SYSTEM_HELPER", probe, "-o", helper], helper)
    build("runtime-build", [cc, *flags, "-I", runtime, probe, "-lm", "-o", binary], binary)
    require(raw_command("system-runtime", by_run["system-runtime"]["command"], [binary, helper, work])
            == (RUNTIME_OUT, RUNTIME_ERR), "system direct runtime probe")
    hashes = {}
    for role, compiler in stages.items():
        for case in cases:
            label = role + "-" + case["id"]
            row = by_run[label]
            source = ROOT / "selfhost/tests" / case["file"]
            local = work / role / case["id"]
            generated, binary = local / "program.c", local / "program"
            artifact(support, row["source"], source)
            artifact(support, row["generated"], generated)
            require(row["producer"] == role and raw_command(label + "-emit", row["emit"],
                    [compiler, "emit-c", source, "-o", generated], ROOT, frontend=True) == (b"", b""),
                    "system frontend export " + label)
            require(generated.read_bytes() == (Path(bootstrap["work"]) / "programs" / case["id"] / "stage2.c").read_bytes(),
                    "system C differs from frozen bootstrap")
            hashes.setdefault(case["id"], []).append(support.digest(generated))
            build(label + "-build", [cc, *flags, "-I", runtime, generated, "-lm", "-o", binary], binary)
            require(raw_command(label, row["command"], [binary], local) ==
                    (case["stdout"].encode(), case.get("stderr", "").encode()), "system fixture output " + label)
    require(report["generated_c_by_case"] == hashes and all(len(set(v)) == 1 for v in hashes.values()), "system C equality")
    package = verify_package(output, archive, prefix="system-sanitize")
    return {"schema": "yavo-system-sanitizers-verification/1", "status": "passed",
            "reference_mode": "frozen-fixtures", "bootstrap_receipt_sha256": upstream["receipt_sha256"],
            "receipt_sha256": support.sha(raw), "interface_executions": len(labels),
            "runtime_executions": 1, "capability_controls": 3, "package": package}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    archive = (args.archive or output.with_suffix(".tar.gz")).resolve()
    witness = archive.with_suffix(archive.suffix + ".verification.json")
    witness.unlink(missing_ok=True)
    try:
        result = verify(output, args.bootstrap_output, archive)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        result = {"status": "failed", "error": str(error)}
    support.save(witness, result)
    print(json.dumps(result))
    return int(result["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())

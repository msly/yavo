#!/usr/bin/env python3
"""Mandatory Linux GCC ASan+UBSan for the public system runtime and both frontends."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_sanitize as sanitizer
import csv_support as support
import selfhost_driver as driver
import core_environment

SYSTEM_CASES = {
    "system49_env", "system49_temp", "system49_process_failure",
    "system49_evaluation_order", "system49_slice",
    "system49_failure_cleanup", "system49_invalid_paths",
}


def qualified_producers(bootstrap_path, bound, live_reference=False):
    bootstrap_path = bootstrap_path.resolve()
    if bootstrap_path.is_dir():
        bootstrap_path /= "receipt.json"
    bootstrap = json.loads(bootstrap_path.read_bytes())
    before = None
    if not live_reference:
        before = core_environment.inspect(support.ROOT, os.environ, require_source_free=True)
        if (driver.reference_mode(bootstrap) != "frozen-fixtures"
                or bootstrap.get("validation_tier") != "full-fixtures"):
            raise ValueError("system sanitizers require a complete source-free frozen semantic bootstrap")
    else:
        driver.live_reference(bootstrap, "historical system sanitizer comparison")
    stages, upstream = driver.bootstrap_drivers(bootstrap_path, bound)
    if not live_reference and "full_fixtures" not in upstream:
        raise ValueError("complete frozen fixture replay required")
    if live_reference:
        reference = Path(bootstrap["inputs"]["stage0"]["path"]).resolve()
        stages = [("stage0", reference), ("stage2", dict(stages)["stage2"])]
    if len(stages) != 2 or stages[0][1] == stages[1][1]:
        raise ValueError("system sanitizer producers must be two distinct compiler paths")
    return bootstrap, dict(stages), upstream, before


def select_cases(bootstrap):
    manifest_path = support.ROOT / "selfhost/tests/cases.json"
    if bootstrap["inputs"]["manifest_sha256"] != support.digest(manifest_path):
        raise ValueError("system fixture manifest differs from validated bootstrap")
    selected = [case for case in json.loads(manifest_path.read_bytes())["cases"] if case["id"] in SYSTEM_CASES]
    if (len(selected) != len(SYSTEM_CASES) or {case["id"] for case in selected} != SYSTEM_CASES
            or any(case["kind"] != "run" or "environment" in case or "source_prefix" in case for case in selected)):
        raise ValueError("system API regression inventory changed")
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--live-reference", action="store_true", help="historical stage0/stage2 only; not source-free qualification")
    parser.add_argument("--output", type=Path,
                        default=support.ROOT / "compiler/target/ci/system-sanitize")
    args = parser.parse_args()
    output = args.output.resolve()
    if (args.bootstrap_output.resolve() in (output, output / "receipt.json")):
        parser.error("bootstrap and system receipts must be distinct")
    output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    report = {
        "schema": "yavo-system-sanitizers/1", "status": "running", "required": True,
        "work": str(directory), "controls": [], "builds": [], "runs": [],
        "scope": "Linux system runtime and both independently identified frontend exports",
        "formal": not args.live_reference,
        "reference_mode": "live-stage0" if args.live_reference else "frozen-fixtures",
        "limits": ["ASan+UBSan only; no TSan or Windows/macOS sanitizer claim.",
                   "LeakSanitizer disabled; generated programs and direct probe also use YV_ALLOC_CHECK.",
                   "Native malloc buffers are covered for invalid access, not by YV_ALLOC_CHECK leak counting."],
    }
    bound = {}
    env = dict(os.environ)
    for key in ("LD_PRELOAD", "LD_LIBRARY_PATH", "CFLAGS", "CPPFLAGS", "LDFLAGS",
                "GCC_EXEC_PREFIX", "COMPILER_PATH", "LIBRARY_PATH", "CPATH",
                "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "YAVO_CC", "YAVO_BATCH49_ABSENT_75bcac8f"):
        env.pop(key, None)
    overrides = {"ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:abort_on_error=0",
                 "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "LC_ALL": "C",
                 "YAVO_NO_CACHE": "1"}
    env.update(overrides)

    def bind(path):
        return sanitizer.bind(bound, path)

    def command(label, argv, timeout=120, cwd=directory, frontend=False):
        actual = dict(overrides, PATH="") if frontend else overrides
        return support.execute(argv, directory / "commands" / label, cwd,
                               env, actual, timeout)

    def build(label, argv, binary):
        record, out, err = command(label, argv)
        row = {"id": label, "command": record,
               "passed": sanitizer.completed(record) and binary.is_file()}
        report["builds"].append(row)
        if not row["passed"]:
            raise ValueError(label + " failed: " + err.decode("utf-8", "replace")[:2000])
        row["binary"] = bind(binary)

    def run(label, argv, stdout, stderr=b"", cwd=directory):
        record, out, err = command(label, argv, 30, cwd=cwd)
        row = {"id": label, "command": record, "passed": (
            sanitizer.completed(record) and out == stdout and err == stderr)}
        report["runs"].append(row)
        if not row["passed"]:
            raise ValueError(label + " did not match its frozen output or sanitizer requirement")

    try:
        if sys.platform != "linux":
            raise ValueError("required system sanitizer gate needs Linux")
        bootstrap, stages, upstream, before = qualified_producers(args.bootstrap_output, bound, args.live_reference)
        report.update(bootstrap_receipt_sha256=upstream["receipt_sha256"],
                      producers={name: bind(path) for name, path in stages.items()},
                      source_free_before=before)
        cc_name = shutil.which("gcc")
        if cc_name is None:
            raise ValueError("required system sanitizer gate cannot find system GCC")
        cc = Path(cc_name).resolve()
        report["compiler"] = bind(cc)
        report["flags"] = sanitizer.FLAGS
        report["environment_overrides"] = overrides
        record, out, err = command("gcc-version", [cc, "--version"])
        if not sanitizer.completed(record):
            raise ValueError("cannot establish GCC version")
        report["compiler"]["version"] = out.decode("utf-8", "replace").splitlines()[0]
        report["compiler"]["version_command"] = record
        libraries = {}
        for name in ("libasan.so", "libubsan.so", "libc.so.6", "libgcc_s.so.1"):
            located, out, err = command("locate-" + name, [cc, "-print-file-name=" + name])
            path = Path(out.decode("utf-8", "replace").strip())
            if not sanitizer.completed(located) or not path.is_file():
                raise ValueError("cannot bind required sanitizer/runtime library " + name)
            libraries[name] = bind(path)
        report["compiler"]["libraries"] = libraries
        for path in (Path(__file__), Path(sanitizer.__file__), Path(support.__file__),
                     support.ROOT / "compiler/runtime/yavo_rt.h",
                     support.ROOT / "compiler/toolchain.lock", Path(driver.__file__),
                     Path(core_environment.__file__), support.ROOT / "tools/ci/full_fixture_receipt.py",
                     support.ROOT / "tools/ci/system_sanitize_receipt.py"):
            bind(path)
        control = directory / "capability.c"
        control.write_text(sanitizer.CONTROL, encoding="utf-8", newline="\n")
        bind(control)
        control_binary = directory / "capability"
        build("control-build", [cc, *sanitizer.FLAGS, control, "-lm", "-o", control_binary], control_binary)
        for name, argument, marker in (
                ("clean", None, None),
                ("address", "a", b"AddressSanitizer: heap-use-after-free"),
                ("undefined", "u", b"runtime error: signed integer overflow")):
            record, out, err = command("control-" + name, [control_binary] + ([argument] if argument else []))
            passed = (sanitizer.completed(record) and out == b"9\n" and not err) if marker is None else (
                not record.get("timed_out") and not record.get("launch_error")
                and isinstance(record.get("exit_code"), int) and record["exit_code"] > 0 and marker in err)
            report["controls"].append({"id": name, "passed": passed, "command": record})
        if not all(row["passed"] for row in report["controls"]):
            raise ValueError("sanitizer positive/negative capability controls failed")

        probe = support.ROOT / "tools/ci/system_runtime_probe.c"
        report["probe"] = bind(probe)
        helper = directory / "native child 汉"
        build("helper-build", [cc, "-std=c17", "-O0", "-DYV_SYSTEM_HELPER", probe, "-o", helper], helper)
        binary = directory / "system-runtime"
        build("runtime-build", [cc, *sanitizer.FLAGS, "-I", support.ROOT / "compiler/runtime",
                               probe, "-lm", "-o", binary], binary)
        run("system-runtime", [binary, helper, directory],
            b"probe-stdout\nargv-ok\nsystem-runtime-ok\n",
            b"probe-stderr\nprobe-stdout\nprobe-stderr\n")
        report["runtime_process_calls"] = {
            "normal_exit": 67, "signal_exit": 1, "launch_failure": 33,
            "invalid_arguments": 1,
            "note": "Includes 32 each of exit 37/127 and launch failure; stdout/stderr routing, argv and closed stdout."}

        bind(support.ROOT / "selfhost/tests/cases.json")
        selected = select_cases(bootstrap)
        generated_by_case = {}
        for producer, frontend in stages.items():
            for case in selected:
                local = directory / producer / case["id"]
                local.mkdir(parents=True)
                source = support.ROOT / "selfhost/tests" / case["file"]
                bind(source)
                if bootstrap["inputs"]["fixtures"][case["file"]] != support.digest(source):
                    raise ValueError("system source differs from validated bootstrap: " + case["file"])
                generated = local / "program.c"
                argv = ([frontend, "check", source, "--emit-c", generated] if producer == "stage0"
                        else [frontend, "emit-c", source, "-o", generated])
                label = producer + "-" + case["id"]
                record, out, err = command(label + "-emit", argv, 60, cwd=support.ROOT, frontend=not args.live_reference)
                if not sanitizer.completed(record) or out or err or not generated.is_file():
                    raise ValueError(label + " emission failed")
                identity = bind(generated)
                if not args.live_reference:
                    baseline = directory / "stage1" / case["id"] / "program.c"
                    if producer == "stage2" and generated.read_bytes() != baseline.read_bytes():
                        raise ValueError("stage1/stage2 system C differs: " + case["id"])
                    generated_by_case.setdefault(case["id"], []).append(identity["sha256"])
                    # Both paths must also agree with the qualified full-fixtures C bytes.
                    frozen_c = Path(bootstrap["work"]) / "programs" / case["id"] / "stage2.c"
                    if generated.read_bytes() != frozen_c.read_bytes():
                        raise ValueError("system emission differs from frozen semantic run: " + case["id"])
                program = local / "program"
                build(label + "-build", [cc, *sanitizer.FLAGS, "-I", support.ROOT / "compiler/runtime",
                                        generated, "-lm", "-o", program], program)
                run(label, [program], case["stdout"].encode("utf-8"), cwd=local)
                report["runs"][-1].update(producer=producer, source=support.identity(source),
                                         generated=support.identity(generated), emit=record)
        report["generated_c_by_case"] = generated_by_case
        report["interface_executions"] = 2 * len(selected)
        report["complete_inventory"] = len(report["runs"]) == 1 + 2 * len(selected)
        if not report["complete_inventory"]:
            raise ValueError("system sanitizer execution inventory incomplete")
        changed = [path for path, digest in bound.items() if support.digest(Path(path)) != digest]
        report["inputs_unchanged"] = not changed
        if changed:
            raise ValueError("bound inputs changed: " + ", ".join(changed))
        if not args.live_reference:
            report["source_free_after"] = core_environment.inspect(support.ROOT, os.environ, require_source_free=True)
            if report["source_free_after"] != before:
                raise ValueError("system sanitizer source-free environment changed")
        report["status"] = "passed"
    except (OSError, ValueError, KeyError, TypeError) as error:
        report.update(status="failed", error=type(error).__name__ + ": " + str(error))
    report["bound_inputs"] = bound
    report["execution_count"] = len(report["runs"])
    support.save(directory / "receipt.json", report)
    support.save(output / "receipt.json", report)
    print(json.dumps({"status": report["status"], "receipt": str(output / "receipt.json"),
                      "executions": len(report["runs"]), "error": report.get("error")},
                     ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

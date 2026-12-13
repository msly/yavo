#!/usr/bin/env python3
"""Check narrowly frozen reference C-backend gaps against independent outputs.

Both frontends must accept the exact hashed source. The reference must emit C
and then fail at its declared C-name collision; its output is never executed.
The selfhost program must build and run with allocation checks in both modes.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.dont_write_bytecode = True
import bootstrap

TESTS = bootstrap.SELFHOST / "tests"
COLLISION = re.compile(r"(?:redefinition of|conflicting types for) '[A-Za-z_][A-Za-z0-9_]*'")

# Load the same bounded policy as the other native gates without relying on
# the caller's working directory or modifying the selfhost script's sys.path.
SUPPORT = bootstrap.ROOT / "tools/ci/csv_support.py"


def selfhost_build_timeout():
    spec = importlib.util.spec_from_file_location("gap_command_support", SUPPORT)
    support = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(support)
    return support.backend_build_timeout(sys.platform, 120)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identity(path):
    return {"path": str(path), "sha256": bootstrap.digest(path)}


def validate_manifest(path):
    manifest = json.loads(path.read_bytes())
    require(isinstance(manifest, dict) and manifest.get("schema") == "yavo-reference-backend-gaps/1",
            "unknown reference-backend gap manifest schema")
    cases = manifest.get("cases")
    require(isinstance(cases, list) and bool(cases), "gap manifest must contain cases")
    ids = set()
    for case in cases:
        require(isinstance(case, dict), "gap case must be an object")
        name = case.get("id")
        require(isinstance(name, str) and re.fullmatch(r"[a-z][a-z0-9_]*", name) and name not in ids,
                "invalid or duplicate gap case ID")
        ids.add(name)
        require(isinstance(case.get("file"), str), name + ": missing source path")
        relative = Path(case["file"])
        source = (TESTS / relative).resolve()
        require(not relative.is_absolute() and source.is_relative_to(TESTS.resolve()) and
                source.suffix == ".yv" and source.is_file(), name + ": invalid gap source path")
        sha = case.get("source_sha256")
        require(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha), name + ": invalid source SHA")
        require(bootstrap.digest(source) == sha, name + ": source SHA mismatch")
        require(isinstance(case.get("stdout"), str) and isinstance(case.get("stderr"), str),
                name + ": independent stdout and stderr must be strings")
        require(isinstance(case.get("reason"), str) and bool(case["reason"].strip()), name + ": missing reason")
        error = case.get("stage0_build_error")
        require(isinstance(error, str) and COLLISION.fullmatch(error), name + ": expected error is not a narrow C collision")
    return cases


def check_reference(stage0, source, directory, case, run, result):
    checked = run("stage0-check", [stage0, "check", source])
    require(bootstrap.succeeded(checked), "reference frontend check failed")
    reference_c = directory / "stage0.c"
    emitted = run("stage0-emit", [stage0, "check", source, "--emit-c", reference_c])
    require(bootstrap.succeeded(emitted) and reference_c.is_file() and reference_c.stat().st_size > 0,
            "reference C emission failed")
    result["stage0_c"] = identity(reference_c)

    # The driver emits the same C to a fresh file before invoking the pinned
    # compiler. Require its exact generated-C error, not a toolchain/usage error.
    build_c = directory / "stage0-build.c"
    reference_binary = directory / ("stage0-never-run" + bootstrap.EXE)
    built = run("stage0-build", [stage0, "build", source, "--emit-c", build_c,
                                 "-o", reference_binary], timeout=120)
    diagnostic = re.compile(rb"(?m)^[^\r\n]*[\\/]main\.c:[1-9][0-9]*:[1-9][0-9]*: error: " +
                            re.escape(case["stage0_build_error"].encode("utf-8")) + rb"\r?$")
    matched = diagnostic.search(built["stderr"])
    # Darwin Zig may leave an empty output placeholder after a C error. A
    # failed reference output is never executed; nonempty outputs still fail.
    output_bytes = reference_binary.stat().st_size if reference_binary.is_file() else None
    result["reference_failure"] = {
        "matched_diagnostic": matched.group().decode("utf-8", errors="replace") if matched else None,
        "same_emitted_c": build_c.is_file() and bootstrap.digest(build_c) == result["stage0_c"]["sha256"],
        "output_exists": reference_binary.exists(),
        "output_bytes": output_bytes,
        "executed": False,
    }
    require(not built["record"]["timed_out"] and built["record"]["exit_code"] == 4 and matched is not None and
            b"error: the C compiler rejected generated code" in built["stderr"] and
            result["reference_failure"]["same_emitted_c"] and
            (not reference_binary.exists() or output_bytes == 0),
            "reference build did not fail at the declared generated-C collision")


def build_failure(built, index, mode, source, binary):
    """Only bounded metadata goes to public annotations; raw streams stay in the receipt."""
    record = built["record"]
    try:
        output_file = binary.is_file()
    except OSError:
        output_file = None
    if bootstrap.succeeded(built) and output_file:
        return None
    if record["timed_out"]:
        reason = "timed-out"
    elif record["exit_code"] != 0:
        reason = "nonzero-exit"
    else:
        reason = "output-not-file"
    # Mark only known driver diagnostics. An exit code alone (e.g. 124)
    # does not establish either a timeout or a specific backend error.
    signals = []
    for marker, tag in ((b"C toolchain failed (status ", "backend-status"),
                        (b"cannot start pinned C toolchain:", "backend-launch"),
                        (b"C toolchain failed: cannot ", "output-preparation"),
                        (b"cannot remove temporary directory:", "cleanup")):
        if marker in built["stderr"]:
            signals.append(tag)
    info = {"case_index": index, "stage": "selfhost-" + mode + "-build", "reason": reason,
            "exit_code": record["exit_code"], "timed_out": record["timed_out"],
            "elapsed_ms": round(record["elapsed_seconds"] * 1000), "output_file": output_file,
            "stderr_bytes": len(built["stderr"]), "driver_markers": ",".join(signals) or "none"}
    for name, path in (("source", source), ("output", binary)):
        info[name + "_utf16"] = len(str(path).encode("utf-16-le", "surrogatepass")) // 2
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print("::error title=Yavo backend gap::" + " ".join(f"{k}={v}" for k, v in info.items()), flush=True)
    return info


def check_case(case, index, stage0, selfhost, work, environment, result):
    source = (TESTS / case["file"]).resolve()
    directory = work / ("case-%02d" % index)
    directory.mkdir()
    result.update(id=case["id"], file=case["file"], source=identity(source), reason=case["reason"],
                  expected_stdout=case["stdout"], expected_stderr=case["stderr"],
                  stage0_build_error=case["stage0_build_error"], commands={}, selfhost_runs={})
    require(result["source"]["sha256"] == case["source_sha256"], case["id"] + ": source SHA changed")

    def run(step, argv, timeout=30):
        execution = bootstrap.run(argv, directory / step, environment, timeout=timeout)
        result["commands"][step] = execution["record"]
        return execution

    if stage0 is not None:
        check_reference(stage0, source, directory, case, run, result)
    checked = run("selfhost-check", [selfhost, "check", source])
    require(bootstrap.succeeded(checked), "selfhost frontend check failed")
    selfhost_c = directory / "selfhost.c"
    emitted = run("selfhost-emit", [selfhost, "emit-c", source, "-o", selfhost_c])
    require(bootstrap.succeeded(emitted) and selfhost_c.is_file() and selfhost_c.stat().st_size > 0,
            "selfhost C emission failed")
    result["selfhost_c"] = identity(selfhost_c)
    result["selfhost_build_timeout_seconds"] = selfhost_build_timeout()
    for mode in ("debug", "release"):
        binary = directory / ("selfhost-" + mode + bootstrap.EXE)
        argv = [selfhost, "build", source, "-o", binary]
        if mode == "release":
            argv.append("--release")
        built = run("selfhost-" + mode + "-build", argv, timeout=result["selfhost_build_timeout_seconds"])
        failure = build_failure(built, index, mode, source, binary)
        if failure:
            result["build_failure"] = failure
            raise ValueError("selfhost " + mode + " build failed")
        executed = run("selfhost-" + mode + "-run", [binary])
        passed = (bootstrap.succeeded(executed) and executed["stdout"] == case["stdout"].encode("utf-8") and
                  executed["stderr"] == case["stderr"].encode("utf-8"))
        result["selfhost_runs"][mode] = {"binary": identity(binary), "passed": passed,
                                         "allocation_check": environment["YAVO_ALLOC_CHECK"] == "1"}
        require(passed, "selfhost " + mode + " execution did not match the independent output")
    require(bootstrap.digest(source) == case["source_sha256"], case["id"] + ": source SHA changed during execution")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    reference = parser.add_mutually_exclusive_group(required=True)
    reference.add_argument("--stage0", type=Path, help="also reproduce the frozen reference backend failure")
    reference.add_argument("--selfhost-only", action="store_true", help="check the independent program outputs")
    parser.add_argument("--selfhost", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=TESTS / "reference-backend-gaps.json")
    args = parser.parse_args()
    report_path = args.json.resolve()
    stage0 = args.stage0.resolve() if args.stage0 else None
    selfhost, manifest = args.selfhost.resolve(), args.manifest.resolve()
    inputs = {"selfhost": selfhost, "manifest": manifest, "build_timeout_policy": SUPPORT,
              "runner": Path(__file__).resolve(), "bootstrap": bootstrap.SELFHOST / "bootstrap.py",
              "runtime": bootstrap.COMPILER / "runtime/yavo_rt.h", "toolchain": bootstrap.COMPILER / "toolchain.lock"}
    if stage0 is not None:
        inputs["stage0"] = stage0
    if report_path in inputs.values() or report_path.is_relative_to(TESTS.resolve()):
        parser.error("report path must not overwrite acceptance inputs or test sources")
    report = {"schema": "yavo-reference-backend-gap-results/1", "status": "running", "passed": False,
              "reference_mode": "live-stage0" if stage0 else "frozen-fixtures",
              "inputs": {}, "cases": [], "failures": []}
    try:
        # Validate every source before launching any compiler, including when a
        # temporary manifest is supplied to exercise the acceptance gate itself.
        cases = validate_manifest(manifest)
        report["inputs"] = {name: identity(path) for name, path in inputs.items()}
        report_path.parent.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="gap-", dir=report_path.parent))
        report["work"] = str(work)
        environment = dict(os.environ, YAVO_ALLOC_CHECK="1", YAVO_NO_CACHE="1")
        for key in ("YAVO_CC", "YAVO_CACHE_TRACE", "YAVO_UPDATE_BASELINE"):
            environment.pop(key, None)
        report["environment"] = {key: environment[key] for key in ("YAVO_ALLOC_CHECK", "YAVO_NO_CACHE")}
        for index, case in enumerate(cases, 1):
            result = {"id": case["id"], "passed": False}
            report["cases"].append(result)
            try:
                check_case(case, index, stage0, selfhost, work, environment, result)
                result["passed"] = True
            except (OSError, ValueError, RuntimeError) as error:
                result["failure"] = str(error)
                report["failures"].append(case["id"] + ": " + str(error))
            bootstrap.save(report_path, report)
        unchanged = (all(bootstrap.digest(Path(item["path"])) == item["sha256"] for item in report["inputs"].values()) and
                     all(bootstrap.digest(TESTS / case["file"]) == case["source_sha256"] for case in cases))
        report["inputs_unchanged"] = unchanged
        require(unchanged, "an acceptance input changed during execution")
    except (OSError, ValueError, RuntimeError) as error:
        report["failures"].append(str(error))
    report["summary"] = {"total": len(report["cases"]),
                         "passed": sum(case["passed"] for case in report["cases"]),
                         "failed": sum(not case["passed"] for case in report["cases"]),
                         "selfhost_runs": sum(len(case.get("selfhost_runs", {})) for case in report["cases"])}
    report["passed"] = bool(report["cases"]) and not report["failures"] and all(case["passed"] for case in report["cases"])
    report["status"] = "passed" if report["passed"] else "failed"
    bootstrap.save(report_path, report)
    print(json.dumps({"status": report["status"], "summary": report["summary"], "failures": report["failures"],
                      "json": str(report_path)}, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())

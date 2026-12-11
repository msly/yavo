#!/usr/bin/env python3
"""Original 113 P0 checks and 65 programs through both ordinary selfhost drivers.

Debug/Release builds actually invoke locked Zig through a transparent native
witness. Each invocation preserves its argv, cwd, private C and runtime header.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as support
import p0_native_diagnostics as diagnostics
import runtime_retirement as shared
import selfhost_driver as driver
sys.path.insert(0, str(support.ROOT / "tools/sanitizers"))
import p0_contract

ROOT = support.ROOT
ORACLE = ROOT / "tools/sanitizers/oracle/alloc-check-test-source.txt"
ORACLE_SHA = "3501f19341772816ed722229ba49c96ad290706d7f7a8935fb417edd5e98fb2f"
BACKEND = ROOT / "tools/ci/p0_native_backend.c"
CONTROL = ROOT / "tools/ci/p0_alloc_control.c"
SCHEMA = "yavo-p0-native-allocation/1"
ENV = shared.BASE_ENV
require = shared.require


def initial_inputs(bound):
    require(support.digest(ORACLE) == ORACLE_SHA, "original alloc_check.rs protocol changed")
    contract = p0_contract.inventory(ROOT)
    cases = contract["cases"]
    require(len(cases) == 65 and len({c["entry"] for c in cases}) == 65
            and sum(c["kind"] == "run" for c in cases) == 50
            and sum(c["kind"] == "panic" for c in cases) == 15, "complete 50 normal and 15 panic original P0 programs")
    diagnostics.inventory(bound)
    files = [ORACLE, ROOT / p0_contract.ORACLE, ROOT / "tools/sanitizers/expectations.json", BACKEND, CONTROL,
             ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock"]
    files.extend(sorted((ROOT / "compiler/tests/p0").rglob("*.yv")))
    files.extend(ROOT / "tools/ci" / name for name in (
        "p0_native.py", "p0_native_receipt.py", "runtime_retirement.py", "runtime_retirement_receipt.py",
        "csv_support.py", "windows_support.py", "csv_receipt.py", "csv_sanitize.py", "selfhost_driver.py",
        "full_fixture_receipt.py", "core_environment.py", "test_summary_receipt.py", "package_test_summary.py"))
    files.append(ROOT / "tools/sanitizers/p0_contract.py")
    for path in files:
        shared.bind(bound, path)
    return contract, cases


def copied_sources():
    sources = {source.name: source for source in (BACKEND, CONTROL, ROOT / "compiler/runtime/yavo_rt.h", ORACLE)}
    sources["p0-test-source.txt"] = ROOT / p0_contract.ORACLE
    sources["expectations.json"] = ROOT / "tools/sanitizers/expectations.json"
    for path in diagnostics.files():
        sources["diagnostic-reference/" + path.relative_to(ROOT / "tools/ci").as_posix()] = path
    for source in sorted((ROOT / "compiler/tests/p0").rglob("*.yv")):
        sources["sources/" + source.relative_to(ROOT).as_posix()] = source
    return sources


def backend_flags(mode):
    return ["cc", "-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK",
            *( ["-O0", "-g"] if mode == "debug" else ["-O2", "-s"] )]


def build_environment(work, place, zig):
    return {**ENV, "YAVO_NO_PCH": "1", "YAVO_CC": "", "YAVO_HOME": str(work / "witness-home"),
            "YAVO_P0_REAL_ZIG": str(zig), "YAVO_P0_WITNESS": str(place / "witness"),
            **{name: str(place / "temporary") for name in ("TMPDIR", "TMP", "TEMP")}}


def witness(place, zig, binary, emitted, mode):
    directory = place / "witness"
    require({p.name for p in directory.iterdir()} == {"argv.bin", "cwd.bin", "input.c", "yavo_rt.h"},
            "complete native backend witness")
    argv = driver.read_probe_arguments(directory / "argv.bin")
    require(len(argv) == 12 and argv[:7] == [str(zig), *backend_flags(mode)]
            and argv[7] == "-I" and argv[10:] == ["-o", str(binary)], "actual allocation/mode backend arguments")
    private = Path(argv[8])
    require(private.parent == place / "temporary" and private.name.startswith("yavo-selfhost-")
            and Path(argv[9]) == private / "main.c" and not private.exists()
            and not any((place / "temporary").iterdir()), "exclusive private C and temporary cleanup")
    require(driver.read_probe_arguments(directory / "cwd.bin") == [str(ROOT / "compiler")], "actual backend cwd")
    require((directory / "input.c").read_bytes() == emitted.read_bytes(), "backend compiled the reviewed C")
    require((directory / "yavo_rt.h").read_bytes() == (ROOT / "compiler/runtime/yavo_rt.h").read_bytes(),
            "backend compiled current allocation runtime")
    return {"arguments": argv, "artifacts": [support.identity(p) for p in sorted(directory.iterdir())]}


def matches(case, record, out, err):
    wanted = case["expected"]
    require(type(record["exit_code"]) is int and record["exit_code"] == wanted["exit_code"]
            and record["timed_out"] is False and record["launch_error"] is None
            and b"alloc-check" not in err, "original no-leak/no-double-drop predicate " + case["entry"])
    require(out == wanted["stdout"].encode("utf-8"), "source-frozen P0 stdout " + case["entry"])
    panic = wanted["panic"]
    if panic is None:
        require(err == wanted["stderr"].encode("utf-8"), "source-frozen P0 stderr " + case["entry"])
    else:
        line = next((line for line in err.decode("utf-8", errors="strict").splitlines() if line.startswith("yavo panic [")), "")
        require(line.startswith("yavo panic [" + panic["category"] + "] at ")
                and (panic["line"] is None or f':{panic["line"]}:{panic["column"]}: ' in line),
                "original P0 panic category and primary position " + case["entry"])


def counts(report, cases):
    kinds = {case["id"]: case["kind"] for case in cases}
    result = {"cases": 65, "emissions": len(report["emissions"]), "builds": len(report["runs"]),
              "runs": sum(row["passed"] is True for row in report["runs"]), "controls": len(report["controls"]),
              "diagnostics": {"sources": 113, "checks": len(report["checks"]),
                  "passed": sum(row["passed"] is True for row in report["checks"])},
              "diagnostic_source_dispositions": {"first_error_projection_sources": 40,
                  "accepted_full103_diagnostic_sources": 22, "restored_box_warning_sources": 1}}
    for label, kind, size in (("normal", "run", 50), ("panic", "panic", 15)):
        rows = [row for row in report["runs"] if kinds[row["id"]] == kind]
        result[label] = {"cases": size, "builds": len(rows), "runs": sum(row["passed"] is True for row in rows)}
    return result


def control_matches(name, record, out, err):
    require(type(record["exit_code"]) is int and record["timed_out"] is False
            and record["launch_error"] is None and out == b"", "allocation control completion")
    if name == "clean":
        require(record["exit_code"] == 0 and err == b"", "clean allocation counter control")
    else:
        marker = b"1 heap block(s) still alive at exit" if name == "leak" else b"a heap block was freed twice"
        require(record["exit_code"] == 102 and b"alloc-check" in err and marker in err,
                "allocation counter detects " + name)


def produce(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output)).resolve()
    bound = {}
    report = {"schema": SCHEMA, "status": "failed", "formal": args.selfhost_preflight is None,
              "reference_mode": "frozen-fixtures" if args.selfhost_preflight is None else "development-preflight",
              "platform": sys.platform, "work": str(work), "emissions": [], "runs": [], "controls": [], "checks": [],
              "control_builds": [], "changed_inputs": [], "failures": [],
              "origin": shared.REVISION + ":compiler/tests/alloc_check.rs",
              "diagnostic_origin": shared.REVISION + ":compiler/tests/p0.rs"}
    cases = []
    def persist():
        report["inputs"] = dict(sorted(bound.items()))
        if cases:
            report["counts"] = counts(report, cases)
        support.save(work / "receipt.json", report)
        support.save(output / "receipt.json", report)
    try:
        contract, cases = initial_inputs(bound)
        diagnostic_contract = diagnostics.inventory(bound)
        report.update(contract=contract, oracle=support.identity(ORACLE))
        report.update(diagnostic_manifest=support.identity(diagnostics.CONTRACT),
                      diagnostic_reference_manifest=support.identity(diagnostics.REFERENCE / "manifest.json"),
                      diagnostic_source_counts=diagnostic_contract["counts"])
        producers, upstream, environment_before = shared.qualified_producers(args.bootstrap_output, bound, args.selfhost_preflight)
        report.update(bootstrap=upstream, source_free_before=environment_before,
                      compilers=[{"role": role, "artifact": support.identity(path)} for role, path in producers])
        zig, version, archive_sha = support.locked_zig()
        report["zig"] = {"artifact": shared.bind(bound, zig), "version": version, "locked_archive_sha256": archive_sha}
        if upstream is not None:
            require(str(zig) == upstream["zig"]["path"] and support.digest(zig) == upstream["zig"]["sha256"], "qualified P0 Zig")
        environment = {key: value for key, value in os.environ.items() if key not in (*shared.REMOVED_ENV,
            "YAVO_CACHE_TRACE", "YAVO_CACHE_CONTEXT", "YAVO_DRIVER_PROBE_MODE", "YAVO_P0_REAL_ZIG", "YAVO_P0_WITNESS")}
        cwd = ROOT / "compiler"
        inputs = work / "inputs"
        inputs.mkdir()
        for name, source in copied_sources().items():
            target = inputs / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        report["copied_inputs"] = [support.identity(p) for p in sorted(inputs.rglob("*")) if p.is_file()]
        for role, compiler in producers:
            for case in diagnostic_contract["cases"]:
                record, out, err = shared.execute([compiler, "check", ROOT / case["entry"], "--json-diagnostics"],
                    work / "checks" / role / case["id"], cwd, environment, {**ENV, "PATH": ""}, 30)
                row = {"frontend": role, "id": case["id"], "command": record, "passed": False,
                       "disposition": case.get("disposition")}
                report["checks"].append(row)
                try:
                    row["observed"] = diagnostics.matches(case, record, out, err)
                    row["passed"] = True
                except (ValueError, KeyError, TypeError, UnicodeError) as error:
                    report["failures"].append({"id": role + "/" + case["id"], "error": str(error)})
                persist()
        wrapper = work / "witness-home/toolchains" / zig.parent.name / zig.name
        wrapper.parent.mkdir(parents=True)
        argv = [zig, "cc", "-std=c17", "-O2", inputs / BACKEND.name, "-o", wrapper]
        if sys.platform == "win32":
            argv.append("-municode")
        record, out, err = shared.execute(argv, work / "witness-build", cwd, environment, ENV,
                                          support.backend_build_timeout(sys.platform, 180))
        report["witness_build"] = {"command": record}
        require(driver.completed(record) and not out and not err and wrapper.is_file(), "transparent backend witness build")
        report["witness_build"]["binary"] = support.identity(wrapper)
        for mode in shared.NATIVE_MODES:
            binary = work / ("allocation-control-" + mode + (".exe" if sys.platform == "win32" else ""))
            argv = [zig, *backend_flags(mode), "-I", inputs, inputs / CONTROL.name, "-o", binary]
            record, out, err = shared.execute(argv, work / "controls" / mode / "build", cwd, environment, ENV,
                                              support.backend_build_timeout(sys.platform, 180))
            row = {"mode": mode, "command": record}
            report["control_builds"].append(row)
            require(driver.completed(record) and not out and not err and binary.is_file(), "allocation controls build")
            row["binary"] = support.identity(binary)
            for name in ("clean", "leak", "underflow"):
                record, out, err = shared.execute([binary, name], work / "controls" / mode / name, cwd, environment, ENV, 30)
                row = {"mode": mode, "id": name, "command": record, "passed": False}
                report["controls"].append(row)
                control_matches(name, record, out, err)
                row["passed"] = True
        emitted = {}
        for role, compiler in producers:
            for case in cases:
                source = ROOT / case["entry"]
                target = work / "emitted" / role / (case["id"] + ".c")
                target.parent.mkdir(parents=True, exist_ok=True)
                record, out, err = shared.execute([compiler, "emit-c", source, "-o", target],
                    work / "emissions" / role / case["id"], cwd, environment, {**ENV, "PATH": ""}, 120)
                row = {"frontend": role, "id": case["id"], "command": record}
                report["emissions"].append(row)
                require(driver.completed(record) and not out and not err and target.is_file(), "P0 C emission")
                row["c"] = support.identity(target)
                emitted[(role, case["id"])] = target
                if role == "stage2":
                    require(target.read_bytes() == emitted[("stage1", case["id"])].read_bytes(), "P0 both frontends C equality")
            for mode in shared.NATIVE_MODES:
                for case in cases:
                    source = ROOT / case["entry"]
                    place = work / "cases" / role / mode / case["id"]
                    place.mkdir(parents=True)
                    (place / "temporary").mkdir()
                    (place / "witness").mkdir()
                    binary = place / ("probe.exe" if sys.platform == "win32" else "probe")
                    exported = place / "build.c"
                    argv = [compiler, "build", source, "-o", binary, "--emit-c", exported]
                    if mode == "release":
                        argv.append("--release")
                    env = build_environment(work, place, zig)
                    record, out, err = shared.execute(argv, place / "build", cwd, environment, env,
                                                      support.backend_build_timeout(sys.platform, 180))
                    row = {"frontend": role, "mode": mode, "id": case["id"], "build": record, "passed": False}
                    report["runs"].append(row)
                    # alloc_check.rs requires success, and intentionally permits
                    # compiler warnings (e.g. the original run_box C output).
                    require(driver.completed(record) and binary.is_file() and exported.is_file(),
                            "ordinary P0 driver build " + case["entry"])
                    row.update(binary=support.identity(binary), c=support.identity(exported))
                    require(exported.read_bytes() == emitted[(role, case["id"])].read_bytes(), "build exports standalone C")
                    row["backend"] = witness(place, zig, binary, exported, mode)
                    if sys.platform == "win32" and mode == "debug":
                        pdb = binary.with_suffix(".pdb")
                        require(pdb.is_file() and pdb.stat().st_size > 0, "Windows Debug PDB")
                        row["pdb"] = support.identity(pdb)
                    record, out, err = shared.execute([binary], place / "run", cwd, environment, ENV, 30)
                    row["execution"] = record
                    matches(case, record, out, err)
                    row["passed"] = True
                    persist()
        report["source_free_after"] = (shared.core_environment.inspect(ROOT, os.environ, require_source_free=True)
                                        if report["formal"] else None)
        require(report["source_free_after"] == report["source_free_before"], "P0 source-free environment changed")
        report["changed_inputs"] = [name for name, sha in bound.items() if support.digest(Path(name)) != sha]
        require(not report["changed_inputs"], "P0 bound input changed")
        require(support.identity(wrapper) == report["witness_build"]["binary"], "backend wrapper changed during P0 builds")
        require(not report["failures"], "P0 source-exact accepted diagnostics differ")
        report["status"] = "passed"
    except Exception as error:
        report["error"] = str(error)
    finally:
        persist()
    print(json.dumps({"status": report["status"], "formal": report["formal"], "work": str(work),
                      "counts": report.get("counts"), "error": report.get("error")}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bootstrap-output", type=Path)
    source.add_argument("--selfhost-preflight", nargs=2, metavar=("STAGE1", "STAGE2"))
    parser.add_argument("--output", type=Path, required=True)
    return produce(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())

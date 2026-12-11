#!/usr/bin/env python3
"""Frozen original blockers, provenance, generics, index, mutref and Arena semantics."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as support
import p0_native
import runtime_retirement as shared
import selfhost_driver as driver

ROOT = support.ROOT
FIXTURES = ROOT / "tools/ci/semantic104"
MANIFEST_SHA256 = "f3ed38a07d21bc6d58f4ee82fe0f7c192548f12cb1ca6e02fa1fbc4bcbaa229a"
SUPPLEMENT_SHA256 = "17faff96ec443d63b0af14abdf6560ff3a9040d8576c520b6d2fddb637d6b778"
SOURCE_UNIT_SHA256 = "74d965f0de0478aa5f08190e00e3d5accddaeab386996a9f28c3e24ff312d97f"
SCHEMA = "yavo-semantic-retirement/1"
ENV = shared.BASE_ENV
require = shared.require


def source_unit_inputs():
    path = FIXTURES / "fix-unit104.json"
    require(support.digest(path) == SOURCE_UNIT_SHA256, "original fix unit vector manifest")
    spec = importlib.util.spec_from_file_location("semantic_original_fix_units", FIXTURES / "fix_units.py")
    extractor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extractor)
    manifest = json.loads(path.read_bytes())
    original = ROOT / extractor.EXCERPT
    raw = original.read_bytes()
    require(support.sha(raw) == extractor.EXCERPT_SHA256 and len(raw) == extractor.EXCERPT_END - extractor.EXCERPT_START,
            "original fix test excerpt bytes")
    require(manifest["schema"] == "yavo-original-fix-unit-vectors/1" and manifest["candidate_output_used"] is False
            and manifest["source_commit"] == shared.REVISION and manifest["original_test"] == extractor.ORIGINAL_TEST
            and manifest["original_file"] == {"path": extractor.ORIGINAL_PATH, "bytes": extractor.EXCERPT_END,
                "sha256": extractor.ORIGINAL_SHA256}
            and manifest["excerpt"] == {"path": extractor.EXCERPT, "bytes": len(raw), "sha256": extractor.EXCERPT_SHA256,
                "start": extractor.EXCERPT_START, "end": extractor.EXCERPT_END}, "original fix unit provenance")
    vectors = extractor.vectors(raw.decode("utf-8"))
    require(manifest["vectors"] == vectors and manifest["implementation_modules"] == list(extractor.MODULES),
            "all eight original edit vectors and actual module closure")
    require(len(manifest["cases"]) == 1, "single original edit helper program")
    case = manifest["cases"][0]
    source = extractor.harness(vectors)
    require(case == {"id": "fix-unit-edits", "suite": "fix_source_unit", "test": extractor.ORIGINAL_TEST,
        "kind": "run", "file": "source_units/fix-edits.yv", "bytes": len(source), "sha256": support.sha(source),
        "expected": {"exit": 0, "stdout": extractor.expected_stdout(vectors), "stderr": "", "build_stderr_empty": True,
                     "modes": list(shared.NATIVE_MODES), "alloc_check": True}}, "derived direct helper invocation")
    require((FIXTURES / case["file"]).read_bytes() == source, "frozen harness is derived from original vectors")
    return manifest


def frozen_inputs(bound):
    require(support.digest(FIXTURES / "manifest.json") == MANIFEST_SHA256, "semantic original manifest changed")
    manifest = json.loads((FIXTURES / "manifest.json").read_bytes())
    require(manifest["schema"] == "yavo-semantic-retirement-inputs/1"
            and manifest["source_commit"] == shared.REVISION and manifest["candidate_output_used"] is False,
            "semantic independent provenance")
    spec = importlib.util.spec_from_file_location("semantic_original_extractor", FIXTURES / "extract.py")
    extractor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extractor)
    originals, external = {}, {}
    require(list(manifest["originals"]) == list(extractor.SUITES), "original semantic suite inventory")
    for suite, row in manifest["originals"].items():
        path = FIXTURES / row["file"]
        require(path.stat().st_size == row["bytes"] and support.digest(path) == row["sha256"], "original Rust harness bytes " + suite)
        originals[suite] = path.read_text(encoding="utf-8")
        require(list(extractor.tests(originals[suite])) == row["tests"], "all original tests " + suite)
        require(extractor.selected_tests(suite, originals[suite]) == row["selected_tests"], "selected original semantic tests " + suite)
    require(set(manifest["external"]) == set(extractor.EXTERNAL), "original external semantic inputs")
    for key, row in manifest["external"].items():
        path = FIXTURES / row["file"]
        require(row["origin"] == extractor.EXTERNAL[key] and path.stat().st_size == row["bytes"]
                and support.digest(path) == row["sha256"], "original external input " + key)
        external[key] = path.read_text(encoding="utf-8")
    derived = extractor.derive(originals, external)
    require(len(derived) == len(manifest["cases"]) == 167, "complete semantic input inventory")
    for actual, row in zip(derived, manifest["cases"]):
        source = actual.pop("_source")
        require(actual == row and (FIXTURES / row["file"]).read_bytes() == source,
                "original literal/loop expansion " + row["id"])
    require(manifest["inventory"] == {suite: {
        "tests": len(row["selected_tests"]),
        "checks": sum(c["suite"] == suite and c["kind"] == "check" for c in manifest["cases"]),
        "run_programs": sum(c["suite"] == suite and c["kind"] == "run" for c in manifest["cases"])
    } for suite, row in manifest["originals"].items()}, "derived semantic inventory")
    supplement_path = FIXTURES / "place_deref.json"
    require(support.digest(supplement_path) == SUPPLEMENT_SHA256, "independent place regression manifest")
    supplement = json.loads(supplement_path.read_bytes())
    require(supplement["schema"] == "yavo-semantic-place-regressions/1"
            and supplement["candidate_output_used"] is False and supplement["original_suite"] is False,
            "supplemental regression provenance")
    require([(c["id"], c["kind"]) for c in supplement["cases"]] == [
        ("place-deref-order", "run"), ("place-deref-read", "run"),
        ("place-deref-readonly", "check"), ("place-deref-borrowed", "check")], "four separate place regressions")
    for case in supplement["cases"]:
        source = FIXTURES / case["file"]
        require(source.parent == FIXTURES / "supplemental" and source.stat().st_size == case["bytes"]
                and support.digest(source) == case["sha256"], "frozen independent place input")
    manifest["supplemental"] = supplement
    manifest["source_units"] = source_unit_inputs()
    paths = [FIXTURES / "manifest.json", FIXTURES / "extract.py", supplement_path,
             *[FIXTURES / r["file"] for r in supplement["cases"]],
             *[FIXTURES / r["file"] for r in manifest["originals"].values()],
             *[FIXTURES / r["file"] for r in manifest["external"].values()],
             *[FIXTURES / r["file"] for r in manifest["cases"]], p0_native.BACKEND, p0_native.CONTROL,
             ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock"]
    paths += [FIXTURES / "fix-unit104.json", FIXTURES / "fix_units.py",
              ROOT / manifest["source_units"]["excerpt"]["path"],
              *[FIXTURES / row["file"] for row in manifest["source_units"]["cases"]],
              *[ROOT / name for name in manifest["source_units"]["implementation_modules"]]]
    paths += [ROOT / "tools/ci" / name for name in (
        "semantic_retirement.py", "semantic_retirement_receipt.py", "p0_native.py", "p0_native_diagnostics.py",
        "runtime_retirement.py", "runtime_retirement_receipt.py", "csv_support.py", "windows_support.py",
        "csv_sanitize.py", "csv_receipt.py", "selfhost_driver.py", "full_fixture_receipt.py",
        "core_environment.py", "test_summary_receipt.py", "package_test_summary.py")]
    for path in paths:
        shared.bind(bound, path)
    return manifest


def check_contract(case):
    expected = case["expected"]
    if "disposition" in case:
        disposition = case["disposition"]
        require(case["id"] in ("blockers-03", "blockers-04") and case["suite"] == "selfhost_blockers"
                and case["test"] == "local_and_parameter_shadowing_do_not_create_exits"
                and expected == {"exit": 1, "errors_contains": ["E0001", "E0013"]}
                and disposition["kind"] == "first-error-diagnostic-contract"
                and disposition["expected"] == {"exit": 1, "error_count": 1,
                    "errors_exact": ["E0001"], "first_diagnostic_code": "E0001"},
                "first-error disposition is limited to the two original panic-shadowing programs")
        expected = disposition["expected"]
    require(set(expected) <= {"exit", "error_count", "errors_exact", "errors_contains", "errors_forbid",
        "diagnostics_contains", "diagnostics_forbid", "diagnostic_counts", "first_diagnostic_code", "first_diagnostic_fix"},
        "unknown semantic assertion")
    return expected


def check_output(case, record, out):
    expected = check_contract(case)
    require(type(record["exit_code"]) is int and record["exit_code"] == expected["exit"]
            and record["timed_out"] is False and record["launch_error"] is None, case["id"] + " original check status")
    document = json.loads(out.decode("utf-8", errors="strict"))
    require(isinstance(document, dict), case["id"] + " JSON object")
    predicates = set(expected) - {"exit"}
    if predicates - {"error_count"}:
        diagnostics = document.get("diagnostics")
        require(isinstance(diagnostics, list) and all(isinstance(d, dict) for d in diagnostics), "diagnostic array")
        all_codes = [d.get("code") for d in diagnostics]
        errors = [d.get("code") for d in diagnostics if d.get("severity") == "ERROR"]
        require(all(isinstance(code, str) for code in errors), "error codes are strings")
        if "errors_exact" in expected:
            require(errors == expected["errors_exact"], case["id"] + " exact error sequence/count " + repr(errors))
        for key, codes in (("errors_contains", errors), ("diagnostics_contains", all_codes)):
            if key in expected:
                require(all(code in codes for code in expected[key]), case["id"] + " required " + repr(expected[key]) + "; got " + repr(codes))
        if "diagnostics_forbid" in expected:
            require(not any(code in all_codes for code in expected["diagnostics_forbid"]), case["id"] + " forbidden fallback diagnostic")
        if "errors_forbid" in expected:
            require(not any(code in errors for code in expected["errors_forbid"]), case["id"] + " forbidden ERROR diagnostic")
        for code, count in expected.get("diagnostic_counts", {}).items():
            require(all_codes.count(code) == count, case["id"] + " original diagnostic multiplicity " + code)
        if "first_diagnostic_code" in expected:
            require(bool(diagnostics) and diagnostics[0].get("code") == expected["first_diagnostic_code"],
                    case["id"] + " original first diagnostic")
        if "first_diagnostic_fix" in expected:
            fixes = diagnostics[0].get("fixes") if diagnostics else None
            require(isinstance(fixes, list) and any(isinstance(fix, dict) and fix.get("id") == expected["first_diagnostic_fix"] for fix in fixes),
                    case["id"] + " original diagnostic fix candidate")
    if "error_count" in expected:
        require(type(document.get("error_count")) is int and document["error_count"] == expected["error_count"],
                case["id"] + " original error_count")
    return True


def run_output(case, record, out, err):
    expected = case["expected"]
    require(type(record["exit_code"]) is int and record["exit_code"] == expected["exit"]
            and record["timed_out"] is False and record["launch_error"] is None
            and out == expected["stdout"].encode("utf-8") and err == expected["stderr"].encode("utf-8"),
            case["id"] + " original exact native output")


def copies(manifest):
    names = ["manifest.json", "extract.py", "place_deref.json", "fix-unit104.json", "fix_units.py",
             *[r["file"] for r in manifest["source_units"]["cases"]],
             *[r["file"] for r in manifest["supplemental"]["cases"]], *[r["file"] for r in manifest["originals"].values()],
             *[r["file"] for r in manifest["external"].values()],
             *[r["file"] for r in manifest["cases"]]]
    result = {name: FIXTURES / name for name in names}
    result["source_units/fix.tests.txt"] = ROOT / manifest["source_units"]["excerpt"]["path"]
    result.update({"source_units/" + Path(name).name: ROOT / name
                   for name in manifest["source_units"]["implementation_modules"]})
    result.update({p.name: p for p in (p0_native.BACKEND, p0_native.CONTROL, ROOT / "compiler/runtime/yavo_rt.h")})
    return result


def all_cases(manifest):
    return [*manifest["cases"], *manifest["supplemental"]["cases"], *manifest["source_units"]["cases"]]


def case_source(case, inputs):
    return inputs / case["file"] if case["id"].startswith("fix-unit-") else FIXTURES / case["file"]


def counts(report):
    def subset(name, group="original"):
        def belongs(row):
            return "source_units" if row["id"].startswith("fix-unit-") else "supplemental" if row["id"].startswith("place-deref-") else "original"
        return [row for row in report[name] if belongs(row) == group]
    return {"original_tests": 36, "inputs": 167, "checks": len(subset("checks")), "run_programs": 13,
            "diagnostic_contract_dispositions": sum("disposition" in row for row in report["checks"]),
            "native": sum("execution" in row for row in subset("runs")), "controls": len(report["controls"]),
            "emissions": len(subset("emissions")), "builds": len(subset("runs")),
            "supplemental": {"inputs": 4, "checks": len(subset("checks", "supplemental")), "run_programs": 2,
                "native": sum("execution" in row for row in subset("runs", "supplemental")),
                "emissions": len(subset("emissions", "supplemental")), "builds": len(subset("runs", "supplemental"))},
            "source_units": {"original_tests": 1, "inputs": 1, "assertions": 8, "checks": 0, "run_programs": 1,
                "native": sum("execution" in row for row in subset("runs", "source_units")),
                "emissions": len(subset("emissions", "source_units")), "builds": len(subset("runs", "source_units")),
                "assertion_evaluations": 8 * sum("execution" in row for row in subset("runs", "source_units"))}}


def produce(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output)).resolve()
    bound = {}
    report = {"schema": SCHEMA, "status": "running", "formal": args.selfhost_preflight is None,
              "reference_mode": "frozen-fixtures" if args.selfhost_preflight is None else "development-preflight",
              "work": str(work), "platform": sys.platform, "manifest_sha256": MANIFEST_SHA256,
              "supplemental_manifest_sha256": SUPPLEMENT_SHA256,
              "source_unit_manifest_sha256": SOURCE_UNIT_SHA256,
              "checks": [], "emissions": [], "runs": [], "controls": [], "control_builds": [],
              "failures": [], "changed_inputs": []}
    def persist():
        report["inputs"] = dict(sorted(bound.items()))
        report["counts"] = counts(report)
        support.save(work / "receipt.json", report)
        support.save(output / "receipt.json", report)
    def failure(label, error):
        report["failures"].append({"id": label, "error": str(error)})
        print(json.dumps({"failure": label, "error": str(error)}, ensure_ascii=False), flush=True)
    try:
        manifest = frozen_inputs(bound)
        report["inventory"] = manifest["inventory"]
        producers, upstream, before = shared.qualified_producers(args.bootstrap_output, bound, args.selfhost_preflight)
        report.update(bootstrap=upstream, source_free_before=before,
                      compilers=[{"role": role, "artifact": support.identity(path)} for role, path in producers])
        zig, version, archive_sha = support.locked_zig()
        report["zig"] = {"artifact": shared.bind(bound, zig), "version": version, "locked_archive_sha256": archive_sha}
        if upstream is not None:
            require(str(zig) == upstream["zig"]["path"] and support.digest(zig) == upstream["zig"]["sha256"], "semantic qualified Zig")
        environment = {key: value for key, value in os.environ.items() if key not in (*shared.REMOVED_ENV,
            "YAVO_CACHE_TRACE", "YAVO_CACHE_CONTEXT", "YAVO_DRIVER_PROBE_MODE", "YAVO_P0_REAL_ZIG", "YAVO_P0_WITNESS")}
        cwd, inputs = ROOT / "compiler", work / "inputs"
        for name, source in copies(manifest).items():
            target = inputs / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        report["copied_inputs"] = [support.identity(inputs / name) for name in sorted(copies(manifest))]
        check_cases = [c for c in all_cases(manifest) if c["kind"] == "check"]
        run_cases = [c for c in all_cases(manifest) if c["kind"] == "run"]
        for role, compiler in producers:
            for case in check_cases:
                record, out, err = shared.execute([compiler, "check", case_source(case, inputs), "--json"],
                    work / "checks" / role / case["id"], cwd, environment, {**ENV, "PATH": ""}, 30)
                row = {"frontend": role, "id": case["id"], "command": record, "passed": False}
                if "disposition" in case:
                    row["disposition"] = case["disposition"]
                report["checks"].append(row)
                try:
                    check_output(case, record, out)
                    row["passed"] = True
                except (ValueError, KeyError, TypeError, UnicodeError) as error:
                    failure(role + "/" + case["id"], error)
                persist()
        wrapper = work / "witness-home/toolchains" / zig.parent.name / zig.name
        wrapper.parent.mkdir(parents=True)
        argv = [zig, "cc", "-std=c17", "-O2", inputs / p0_native.BACKEND.name, "-o", wrapper]
        if sys.platform == "win32":
            argv.append("-municode")
        record, out, err = shared.execute(argv, work / "witness-build", cwd, environment, ENV,
                                          support.backend_build_timeout(sys.platform, 180))
        report["witness_build"] = {"command": record}
        require(driver.completed(record) and not out and not err and wrapper.is_file(), "semantic backend witness build")
        report["witness_build"]["binary"] = support.identity(wrapper)
        for mode in shared.NATIVE_MODES:
            binary = work / ("allocation-control-" + mode + driver.EXE)
            record, out, err = shared.execute([zig, *p0_native.backend_flags(mode), "-I", inputs,
                inputs / p0_native.CONTROL.name, "-o", binary], work / "controls" / mode / "build", cwd, environment, ENV,
                support.backend_build_timeout(sys.platform, 180))
            row = {"mode": mode, "command": record}
            report["control_builds"].append(row)
            require(driver.completed(record) and not out and not err and binary.is_file(), "semantic allocation capability build")
            row["binary"] = support.identity(binary)
            for name in ("clean", "leak", "underflow"):
                record, out, err = shared.execute([binary, name], work / "controls" / mode / name, cwd, environment, ENV, 30)
                row = {"mode": mode, "id": name, "command": record, "passed": False}
                report["controls"].append(row)
                p0_native.control_matches(name, record, out, err)
                row["passed"] = True
        emitted = {}
        for role, compiler in producers:
            for case in run_cases:
                target = work / "emitted" / role / (case["id"] + ".c")
                target.parent.mkdir(parents=True, exist_ok=True)
                record, out, err = shared.execute([compiler, "emit-c", case_source(case, inputs), "-o", target],
                    work / "emissions" / role / case["id"], cwd, environment, {**ENV, "PATH": ""}, 120)
                row = {"frontend": role, "id": case["id"], "command": record, "passed": False}
                report["emissions"].append(row)
                try:
                    require(driver.completed(record) and not out and not err and target.is_file(), "semantic C emission")
                    row["c"] = support.identity(target)
                    if role == "stage2":
                        require(target.read_bytes() == emitted[("stage1", case["id"])].read_bytes(), "semantic both frontend C equality")
                    emitted[(role, case["id"])] = target
                    row["passed"] = True
                except (ValueError, KeyError, OSError) as error:
                    failure(role + "/emit/" + case["id"], error)
            for mode in shared.NATIVE_MODES:
                for case in run_cases:
                    place = work / "cases" / role / mode / case["id"]
                    place.mkdir(parents=True)
                    (place / "temporary").mkdir()
                    (place / "witness").mkdir()
                    binary, exported = place / ("probe" + driver.EXE), place / "build.c"
                    argv = [compiler, "build", case_source(case, inputs), "-o", binary, "--emit-c", exported]
                    if mode == "release":
                        argv.append("--release")
                    record, out, err = shared.execute(argv, place / "build", cwd, environment,
                                                      p0_native.build_environment(work, place, zig),
                                                      support.backend_build_timeout(sys.platform, 180))
                    row = {"frontend": role, "mode": mode, "id": case["id"], "build": record, "passed": False}
                    report["runs"].append(row)
                    try:
                        require(driver.completed(record) and binary.is_file() and exported.is_file(), "original semantic driver build")
                        if case["expected"]["build_stderr_empty"]:
                            require(err == b"", "original borrow-provenance build stderr")
                        row.update(binary=support.identity(binary), c=support.identity(exported))
                        require(exported.read_bytes() == emitted[(role, case["id"])].read_bytes(), "ordinary semantic build C equality")
                        row["backend"] = p0_native.witness(place, zig, binary, exported, mode)
                        if sys.platform == "win32" and mode == "debug":
                            pdb = binary.with_suffix(".pdb")
                            require(pdb.is_file() and pdb.stat().st_size > 0, "semantic Windows Debug PDB")
                            row["pdb"] = support.identity(pdb)
                        record, out, err = shared.execute([binary], place / "run", cwd, environment, ENV, 30)
                        row["execution"] = record
                        run_output(case, record, out, err)
                        row["passed"] = True
                    except (ValueError, KeyError, OSError) as error:
                        failure(role + "/" + mode + "/" + case["id"], error)
                    persist()
        report["source_free_after"] = shared.core_environment.inspect(ROOT, os.environ, require_source_free=True) if report["formal"] else None
        require(report["source_free_after"] == before, "semantic source-free environment changed")
        report["changed_inputs"] = [name for name, sha in bound.items() if support.digest(Path(name)) != sha]
        require(not report["changed_inputs"], "semantic bound input changed")
        require(support.identity(wrapper) == report["witness_build"]["binary"], "semantic backend witness changed")
        report["status"] = "failed" if report["failures"] else "passed"
    except Exception as error:
        failure("gate", error)
        report["status"] = "failed"
    finally:
        persist()
    print(json.dumps({"status": report["status"], "formal": report["formal"], "work": str(work),
                      "counts": report["counts"], "failures": report["failures"]}, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bootstrap-output", type=Path)
    source.add_argument("--selfhost-preflight", nargs=2)
    parser.add_argument("--output", type=Path, required=True)
    return produce(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())

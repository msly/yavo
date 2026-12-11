#!/usr/bin/env python3
"""Pure replay of all original semantic predicates and ordinary native products."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import csv_support as support
import p0_native
import runtime_retirement as shared
import runtime_retirement_receipt as evidence
import semantic_retirement as gate
from test_summary_receipt import verify_package

require = evidence.require
artifact = evidence.artifact
COUNTS = {"original_tests": 36, "inputs": 167, "checks": 308, "run_programs": 13,
          "diagnostic_contract_dispositions": 4, "native": 52, "controls": 6, "emissions": 26, "builds": 52,
          "supplemental": {"inputs": 4, "checks": 4, "run_programs": 2, "native": 8, "emissions": 4, "builds": 8},
          "source_units": {"original_tests": 1, "inputs": 1, "assertions": 8, "checks": 0, "run_programs": 1,
                           "native": 4, "emissions": 2, "builds": 4, "assertion_evaluations": 32}}


def verify(output, bootstrap_output=None, archive=None, allow_preflight=False):
    output = Path(output).resolve()
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    require(report["schema"] == gate.SCHEMA and report["status"] == "passed"
            and report["manifest_sha256"] == gate.MANIFEST_SHA256
            and report["supplemental_manifest_sha256"] == gate.SUPPLEMENT_SHA256
            and report["source_unit_manifest_sha256"] == gate.SOURCE_UNIT_SHA256 and report["platform"] == sys.platform
            and report["failures"] == report["changed_inputs"] == [], "semantic successful original contract")
    formal = report.get("formal") is True
    require(formal or allow_preflight, "development preflight cannot qualify semantic retirement")
    require(type(report["formal"]) is bool and report["reference_mode"] ==
            ("frozen-fixtures" if formal else "development-preflight"), "semantic reference mode")
    require(formal or bootstrap_output is None, "Full cannot upgrade development evidence")
    bound = {}
    manifest = gate.frozen_inputs(bound)
    require(report["inventory"] == manifest["inventory"], "all original test groups")
    preflight = None if formal else [row["artifact"]["path"] for row in report["compilers"]]
    producers, upstream, environment = shared.qualified_producers(bootstrap_output, bound, preflight)
    require(report["bootstrap"] == upstream and report["source_free_before"] == report["source_free_after"] == environment,
            "qualified Full and source-free environment")
    require(report["compilers"] == [{"role": role, "artifact": support.identity(path)} for role, path in producers],
            "both qualified semantic frontend identities")
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and (work / "receipt.json").read_bytes() == raw, "current semantic attempt")
    require(not any(path.is_symlink() for path in work.rglob("*")), "linked semantic evidence")
    zig, version, archive_sha = support.locked_zig()
    require(report["zig"] == {"artifact": shared.bind(bound, zig), "version": version,
                              "locked_archive_sha256": archive_sha}, "locked semantic Zig")
    if formal:
        require(str(zig) == upstream["zig"]["path"] and support.digest(zig) == upstream["zig"]["sha256"], "upstream Zig")
    inputs = work / "inputs"
    copies = gate.copies(manifest)
    require({p.relative_to(inputs).as_posix() for p in inputs.rglob("*") if p.is_file()} == set(copies), "archived semantic original inventory")
    require(report["copied_inputs"] == [support.identity(inputs / name) for name in sorted(copies)], "copied semantic identities")
    for name, source in copies.items():
        require((inputs / name).read_bytes() == source.read_bytes(), "original semantic input bytes " + name)
    observed = set()
    cwd = gate.ROOT / "compiler"
    def command(row, logs, argv, env, code=0, timeout=30):
        require(row.get("timeout_seconds") == timeout, "original command deadline " + str(logs))
        return evidence.command(row, logs, argv, cwd, env, code, sys.platform, observed)
    check_cases = [c for c in gate.all_cases(manifest) if c["kind"] == "check"]
    run_cases = [c for c in gate.all_cases(manifest) if c["kind"] == "run"]
    expected_checks = [(role, compiler, case) for role, compiler in producers for case in check_cases]
    require([(row["frontend"], row["id"]) for row in report["checks"]] ==
            [(role, case["id"]) for role, _, case in expected_checks], "complete 308 original and four supplemental checks")
    for row, (role, compiler, case) in zip(report["checks"], expected_checks):
        out, err = command(row["command"], work / "checks" / role / case["id"],
                           [compiler, "check", gate.case_source(case, inputs), "--json"],
                           {**gate.ENV, "PATH": ""}, gate.check_contract(case)["exit"])
        require(row["passed"] is True, "semantic check summary")
        require(row.get("disposition") == case.get("disposition"), "explicit diagnostic-contract disposition")
        gate.check_output(case, row["command"], out)
    wrapper = work / "witness-home/toolchains" / zig.parent.name / zig.name
    argv = [zig, "cc", "-std=c17", "-O2", inputs / p0_native.BACKEND.name, "-o", wrapper]
    if sys.platform == "win32":
        argv.append("-municode")
    out, err = command(report["witness_build"]["command"], work / "witness-build", argv, gate.ENV,
                       timeout=support.backend_build_timeout(report["platform"], 180))
    require(out == err == b"", "semantic transparent witness build")
    artifact(report["witness_build"]["binary"], wrapper)
    require([row["mode"] for row in report["control_builds"]] == list(shared.NATIVE_MODES), "allocation control modes")
    require([(row["mode"], row["id"]) for row in report["controls"]] ==
            [(mode, name) for mode in shared.NATIVE_MODES for name in ("clean", "leak", "underflow")], "allocation capability inventory")
    for build in report["control_builds"]:
        mode = build["mode"]
        binary = work / ("allocation-control-" + mode + gate.driver.EXE)
        artifact(build["binary"], binary)
        out, err = command(build["command"], work / "controls" / mode / "build",
                           [zig, *p0_native.backend_flags(mode), "-I", inputs, inputs / p0_native.CONTROL.name, "-o", binary],
                           gate.ENV, timeout=support.backend_build_timeout(report["platform"], 180))
        require(out == err == b"", "allocation control compile streams")
        for row in [r for r in report["controls"] if r["mode"] == mode]:
            out, err = command(row["command"], work / "controls" / mode / row["id"], [binary, row["id"]], gate.ENV,
                               0 if row["id"] == "clean" else 102)
            require(row["passed"] is True, "allocation capability summary")
            p0_native.control_matches(row["id"], row["command"], out, err)
    expected_emissions = [(role, compiler, case) for role, compiler in producers for case in run_cases]
    require([(row["frontend"], row["id"]) for row in report["emissions"]] ==
            [(role, case["id"]) for role, _, case in expected_emissions], "complete 26 original and four supplemental C emissions")
    emitted = {}
    for row, (role, compiler, case) in zip(report["emissions"], expected_emissions):
        target = work / "emitted" / role / (case["id"] + ".c")
        artifact(row["c"], target)
        out, err = command(row["command"], work / "emissions" / role / case["id"],
                           [compiler, "emit-c", gate.case_source(case, inputs), "-o", target],
                           {**gate.ENV, "PATH": ""}, timeout=120)
        require(row["passed"] is True and out == err == b"" and target.stat().st_size > 0, "semantic C emission")
        emitted[(role, case["id"])] = target
        if role == "stage2":
            require(target.read_bytes() == emitted[("stage1", case["id"])].read_bytes(), "two frontend semantic C bytes")
    expected_runs = [(role, compiler, mode, case) for role, compiler in producers for mode in shared.NATIVE_MODES for case in run_cases]
    require([(row["frontend"], row["mode"], row["id"]) for row in report["runs"]] ==
            [(role, mode, case["id"]) for role, _, mode, case in expected_runs], "complete 52 original and eight supplemental builds/runs")
    for row, (role, compiler, mode, case) in zip(report["runs"], expected_runs):
        place = work / "cases" / role / mode / case["id"]
        binary, exported = place / ("probe" + gate.driver.EXE), place / "build.c"
        artifact(row["binary"], binary)
        artifact(row["c"], exported)
        require(exported.read_bytes() == emitted[(role, case["id"])].read_bytes(), "ordinary semantic C output")
        argv = [compiler, "build", gate.case_source(case, inputs), "-o", binary, "--emit-c", exported]
        if mode == "release":
            argv.append("--release")
        out, err = command(row["build"], place / "build", argv, p0_native.build_environment(work, place, zig),
                           timeout=support.backend_build_timeout(report["platform"], 180))
        if case["expected"]["build_stderr_empty"]:
            require(err == b"", "original borrow build stderr")
        require(row["backend"] == p0_native.witness(place, zig, binary, exported, mode), "actual semantic allocation/mode backend")
        if sys.platform == "win32" and mode == "debug":
            artifact(row["pdb"], binary.with_suffix(".pdb"))
            require(row["pdb"]["bytes"] > 0, "Windows semantic Debug PDB")
        else:
            require("pdb" not in row, "semantic symbol inventory")
        out, err = command(row["execution"], place / "run", [binary], gate.ENV)
        require(row["passed"] is True, "semantic native summary")
        gate.run_output(case, row["execution"], out, err)
    require(set(work.rglob("command.json")) == observed, "complete semantic raw command inventory")
    require(report["counts"] == COUNTS == gate.counts(report), "original semantic counts")
    require(report["inputs"] == dict(sorted(bound.items())), "complete semantic bound input inventory")
    for name, wanted in bound.items():
        require(support.digest(Path(name)) == wanted, "unchanged semantic input " + name)
    package = verify_package(output, Path(archive).resolve(), prefix="semantic-retirement") if archive else None
    return {"schema": "yavo-semantic-retirement-verification/1", "status": "passed", "formal": formal,
            "reference_mode": report["reference_mode"],
            "receipt_sha256": support.sha(raw), "bootstrap_receipt_sha256": upstream["receipt_sha256"] if upstream else None,
            "manifest_sha256": gate.MANIFEST_SHA256, "supplemental_manifest_sha256": gate.SUPPLEMENT_SHA256,
            "source_unit_manifest_sha256": gate.SOURCE_UNIT_SHA256,
            "counts": COUNTS, "raw_commands": len(observed), "package": package}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--allow-preflight", action="store_true")
    args = parser.parse_args()
    witness = args.archive.with_suffix(args.archive.suffix + ".verification.json") if args.archive else args.output.with_suffix(args.output.suffix + ".verification.json")
    witness.unlink(missing_ok=True)
    try:
        result = verify(args.output, args.bootstrap_output, args.archive, args.allow_preflight)
    except (ValueError, KeyError, OSError, TypeError, UnicodeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    support.save(witness, result)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

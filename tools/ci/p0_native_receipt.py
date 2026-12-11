#!/usr/bin/env python3
"""Pure replay of every ordinary P0 build, backend invocation and allocation run."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import csv_support as support
import p0_native as gate
import runtime_retirement as shared
import runtime_retirement_receipt as evidence
from test_summary_receipt import verify_package

require = evidence.require
artifact = evidence.artifact


def verify(output, bootstrap_output=None, archive=None, allow_preflight=False):
    output = Path(output).resolve()
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    require(report["schema"] == gate.SCHEMA and report["status"] == "passed"
            and report["platform"] == sys.platform and report["changed_inputs"] == report["failures"] == []
            and report["origin"] == shared.REVISION + ":compiler/tests/alloc_check.rs"
            and report["diagnostic_origin"] == shared.REVISION + ":compiler/tests/p0.rs", "P0 frozen report")
    formal = report.get("formal") is True
    require(formal or allow_preflight, "development preflight cannot qualify P0 retirement")
    require(type(report["formal"]) is bool and report["reference_mode"] ==
            ("frozen-fixtures" if formal else "development-preflight"), "P0 reference mode")
    require(formal or bootstrap_output is None, "Full qualification cannot upgrade a preflight receipt")
    bound = {}
    contract, cases = gate.initial_inputs(bound)
    require(report["contract"] == contract and report["oracle"] == support.identity(gate.ORACLE), "original P0 protocols")
    diagnostic_contract = gate.diagnostics.inventory(bound)
    require(report["diagnostic_manifest"] == support.identity(gate.diagnostics.CONTRACT)
            and report["diagnostic_reference_manifest"] == support.identity(gate.diagnostics.REFERENCE / "manifest.json")
            and report["diagnostic_source_counts"] == diagnostic_contract["counts"], "retained P0 diagnostic references and dispositions")
    preflight = None if formal else [row["artifact"]["path"] for row in report["compilers"]]
    producers, upstream, environment = shared.qualified_producers(bootstrap_output, bound, preflight)
    require(report["bootstrap"] == upstream and report["source_free_before"] == report["source_free_after"] == environment,
            "P0 complete bootstrap and source-free environment")
    require(report["compilers"] == [{"role": role, "artifact": support.identity(path)} for role, path in producers],
            "P0 both producer identities")
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and (work / "receipt.json").read_bytes() == raw, "P0 current attempt")
    require(not any(path.is_symlink() for path in work.rglob("*")), "linked P0 evidence")
    zig, version, archive_sha = support.locked_zig()
    require(report["zig"] == {"artifact": shared.bind(bound, zig), "version": version,
                              "locked_archive_sha256": archive_sha}, "locked P0 Zig")
    if formal:
        require(str(zig) == upstream["zig"]["path"] and support.digest(zig) == upstream["zig"]["sha256"], "qualified P0 Zig")
    inputs = work / "inputs"
    copies = gate.copied_sources()
    require({p.relative_to(inputs).as_posix() for p in inputs.rglob("*") if p.is_file()} == set(copies), "archived P0 source inventory")
    require(report["copied_inputs"] == [support.identity(inputs / name) for name in sorted(copies)], "P0 copied identities")
    for name, source in copies.items():
        require((inputs / name).read_bytes() == source.read_bytes(), "P0 copied raw source " + name)
    observed = set()
    cwd = gate.ROOT / "compiler"
    def command(record, logs, argv, env, code=0, timeout=30):
        require(record.get("timeout_seconds") == timeout, "original P0 command deadline " + str(logs))
        return evidence.command(record, logs, argv, cwd, env, code, sys.platform, observed)
    expected_checks = [(role, compiler, case) for role, compiler in producers for case in diagnostic_contract["cases"]]
    require([(row["frontend"], row["id"]) for row in report["checks"]] ==
            [(role, case["id"]) for role, _, case in expected_checks], "complete 226 original source diagnostic checks")
    for row, (role, compiler, case) in zip(report["checks"], expected_checks):
        out, err = command(row["command"], work / "checks" / role / case["id"],
                           [compiler, "check", gate.ROOT / case["entry"], "--json-diagnostics"],
                           {**gate.ENV, "PATH": ""}, case["accepted"]["exit"])
        require(row["passed"] is True and row["disposition"] == case.get("disposition")
                and row["observed"] == gate.diagnostics.matches(case, row["command"], out, err),
                "original multisets, exact accepted diagnostics and explicit source-specific dispositions")
    wrapper = work / "witness-home/toolchains" / zig.parent.name / zig.name
    argv = [zig, "cc", "-std=c17", "-O2", inputs / gate.BACKEND.name, "-o", wrapper]
    if sys.platform == "win32":
        argv.append("-municode")
    out, err = command(report["witness_build"]["command"], work / "witness-build", argv, gate.ENV,
                       timeout=support.backend_build_timeout(report["platform"], 180))
    require(out == err == b"", "native transparent backend witness build")
    artifact(report["witness_build"]["binary"], wrapper)
    require([row["mode"] for row in report["control_builds"]] == list(shared.NATIVE_MODES), "allocation capability build modes")
    require([(row["mode"], row["id"]) for row in report["controls"]] ==
            [(mode, name) for mode in shared.NATIVE_MODES for name in ("clean", "leak", "underflow")], "six allocation controls")
    for build in report["control_builds"]:
        mode = build["mode"]
        binary = work / ("allocation-control-" + mode + (".exe" if sys.platform == "win32" else ""))
        artifact(build["binary"], binary)
        out, err = command(build["command"], work / "controls" / mode / "build",
                           [zig, *gate.backend_flags(mode), "-I", inputs, inputs / gate.CONTROL.name, "-o", binary], gate.ENV,
                           timeout=support.backend_build_timeout(report["platform"], 180))
        require(out == err == b"", "allocation control compiler streams")
        for row in [r for r in report["controls"] if r["mode"] == mode]:
            out, err = command(row["command"], work / "controls" / mode / row["id"], [binary, row["id"]],
                               gate.ENV, 0 if row["id"] == "clean" else 102)
            require(row["passed"] is True, "allocation capability summary")
            gate.control_matches(row["id"], row["command"], out, err)
    expected_emissions = [(role, compiler, case) for role, compiler in producers for case in cases]
    require([(row["frontend"], row["id"]) for row in report["emissions"]] ==
            [(role, case["id"]) for role, _, case in expected_emissions], "all 130 standalone normal and panic C emissions")
    emitted = {}
    for row, (role, compiler, case) in zip(report["emissions"], expected_emissions):
        source = gate.ROOT / case["entry"]
        target = work / "emitted" / role / (case["id"] + ".c")
        artifact(row["c"], target)
        out, err = command(row["command"], work / "emissions" / role / case["id"],
                           [compiler, "emit-c", source, "-o", target], {**gate.ENV, "PATH": ""}, timeout=120)
        require(out == err == b"" and target.stat().st_size > 0, "P0 C emission output")
        emitted[(role, case["id"])] = target
        if role == "stage2":
            require(target.read_bytes() == emitted[("stage1", case["id"])].read_bytes(), "P0 both frontends C equality")
    expected_runs = [(role, compiler, mode, case) for role, compiler in producers for mode in shared.NATIVE_MODES for case in cases]
    require([(row["frontend"], row["mode"], row["id"]) for row in report["runs"]] ==
            [(role, mode, case["id"]) for role, _, mode, case in expected_runs], "complete 200 normal and 60 panic ordinary driver builds/runs")
    for row, (role, compiler, mode, case) in zip(report["runs"], expected_runs):
        place = work / "cases" / role / mode / case["id"]
        binary = place / ("probe.exe" if sys.platform == "win32" else "probe")
        exported = place / "build.c"
        source = gate.ROOT / case["entry"]
        artifact(row["binary"], binary)
        artifact(row["c"], exported)
        require(exported.read_bytes() == emitted[(role, case["id"])].read_bytes(), "ordinary driver C equality")
        argv = [compiler, "build", source, "-o", binary, "--emit-c", exported]
        if mode == "release":
            argv.append("--release")
        out, err = command(row["build"], place / "build", argv, gate.build_environment(work, place, zig),
                           timeout=support.backend_build_timeout(report["platform"], 180))
        require(row["backend"] == gate.witness(place, zig, binary, exported, mode),
                "actual backend invocation, allocation flag, compiled C/header, cwd and cleanup")
        if sys.platform == "win32" and mode == "debug":
            artifact(row["pdb"], binary.with_suffix(".pdb"))
            require(row["pdb"]["bytes"] > 0, "Windows P0 Debug PDB")
        else:
            require("pdb" not in row, "P0 symbol inventory")
        out, err = command(row["execution"], place / "run", [binary], gate.ENV, case["expected"]["exit_code"])
        gate.matches(case, row["execution"], out, err)
        require(row["passed"] is True, "P0 run summary")
    require(set(work.rglob("command.json")) == observed, "all P0 raw commands inventoried")
    require(report["counts"] == gate.counts(report, cases) == {"cases": 65, "emissions": 130, "builds": 260, "runs": 260, "controls": 6,
            "normal": {"cases": 50, "builds": 200, "runs": 200}, "panic": {"cases": 15, "builds": 60, "runs": 60},
            "diagnostics": {"sources": 113, "checks": 226, "passed": 226},
            "diagnostic_source_dispositions": {"first_error_projection_sources": 40,
                "accepted_full103_diagnostic_sources": 22, "restored_box_warning_sources": 1}}, "P0 separated exact counts")
    require(report["inputs"] == dict(sorted(bound.items())), "complete P0 bound input inventory")
    for name, wanted in bound.items():
        require(support.digest(Path(name)) == wanted, "unchanged P0 input " + name)
    package = verify_package(output, Path(archive).resolve(), prefix="p0-native") if archive else None
    return {"schema": "yavo-p0-native-allocation-verification/1", "status": "passed", "formal": formal,
            "reference_mode": report["reference_mode"],
            "p0_native_receipt_sha256": support.sha(raw), "bootstrap_receipt_sha256": upstream["receipt_sha256"] if upstream else None,
            "diagnostic_manifest_sha256": gate.diagnostics.CONTRACT_SHA256,
            "diagnostic_reference_sha256": gate.diagnostics.REFERENCE_SHA256,
            "counts": report["counts"], "raw_commands": len(observed), "package": package}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--allow-preflight", action="store_true")
    args = parser.parse_args()
    witness = (args.archive.with_suffix(args.archive.suffix + ".verification.json") if args.archive else
               args.output.with_suffix(args.output.suffix + ".verification.json"))
    witness.unlink(missing_ok=True)
    try:
        result = verify(args.output, args.bootstrap_output, args.archive, args.allow_preflight)
    except (ValueError, KeyError, OSError, UnicodeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    support.save(witness, result)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

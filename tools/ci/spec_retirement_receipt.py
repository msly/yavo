#!/usr/bin/env python3
"""Read-only full-manifest rejudgment and exact portable-archive verification."""
import argparse
from pathlib import Path
import json

import spec_retirement as gate
from test_summary_receipt import verify_package


def verify(output, bootstrap_output, archive=None, allow_development=False):
    output = Path(output).resolve()
    raw = (output / "receipt.json").read_bytes()
    report = gate.read_json(raw)
    require = gate.require
    require(report.get("schema") == gate.SCHEMA and report.get("freeze_sha256") == gate.FREEZE_SHA256
            and report.get("probes_sha256") == gate.PROBES_SHA256 and report.get("reference_mode") == "frozen-fixtures",
            "frozen whole-manifest receipt")
    require(report.get("platform") == gate.sys.platform and report.get("host") == gate.driver.host_key(), "native replay host/platform")
    manifest, baseline, superseded, bound = gate.frozen_inputs()
    if allow_development:
        require(report.get("formal") is False and report.get("status") == "development-passed", "explicit development replay only")
        stages, upstream, before = gate.qualify(None, bound, [r["path"] for r in report["compilers"]])
        require(report.get("bootstrap") is None and report.get("source_free_before") is None
                and report.get("source_free_after") is None, "development may not claim qualification")
    else:
        require(report.get("formal") is True and report.get("status") == "passed", "formal replay cannot upgrade development")
        stages, upstream, before = gate.qualify(bootstrap_output, bound)
        require(gate.same_json(report.get("bootstrap"), upstream) and report.get("source_free_before") == report.get("source_free_after") == before,
                "current qualified Full and actual source-free environment")
    require([r for r, _ in stages] == list(gate.STAGES)
            and gate.same_json(report["compilers"], [{"role": r, **gate.support.identity(p)} for r, p in stages]), "producer identities")
    zig, version, archive_hash = gate.support.locked_zig()
    gate.driver.bind(bound, zig)
    require(gate.same_json(report["zig"], gate.support.identity(zig)) and report["zig_version"] == version
            and report["zig_archive_sha256"] == archive_hash, "locked Zig identity")
    if upstream is not None:
        require(upstream["zig"]["path"] == str(zig) and upstream["zig"]["sha256"] == gate.support.digest(zig), "qualified locked Zig")
    gcc = None
    if report.get("gcc") is not None:
        gcc = Path(report["gcc"]["path"])
        gate.driver.bind(bound, gcc)
        require(gate.same_json(report["gcc"], gate.support.identity(gcc)), "external GCC identity")
    require(gate.same_json(bound, report["inputs"]), "complete execution/replay dependency bindings")
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and work.is_dir() and not work.is_symlink(), "current attempt directory")
    mirror = work / "receipt.json"
    require(mirror.is_file() and not mirror.is_symlink() and mirror.read_bytes() == raw, "byte-identical attempt receipt mirror")
    common = gate.overrides(work, zig)
    require(report["environment_overrides"] == common, "isolated execution environment")
    session = gate.Session(work, common, replay=report, platform=report["platform"])
    actual = gate.evaluate(session, stages, zig, manifest, baseline, superseded, gcc)
    require(actual["passed"] is True and gate.same_json(actual, {k: report[k] for k in actual}), "whole-manifest rejudgment or baseline differs")
    require(all(gate.support.digest(path) == sha for path, sha in bound.items()), "bound inputs changed during replay")
    package = verify_package(output, archive, prefix="spec-retirement") if archive is not None else None
    return {"schema": "yavo-spec-retirement-verification/1", "status": "development-passed" if allow_development else "passed",
            "formal": report["formal"], "reference_mode": report["reference_mode"], "receipt_sha256": gate.support.sha(raw),
            "bootstrap_receipt_sha256": None if upstream is None else upstream["receipt_sha256"],
            "original_cases": 129, "frontend_case_evaluations": len(actual["cases"]),
            "classification_counts": actual["classification_counts"], "baseline": actual["baseline"],
            "native_runs": actual["native_runs"], "commands": len(session.commands), "artifacts": len(session.artifacts),
            "external_sanitizers": actual["external_sanitizers"], "package": package,
            "scope": "Pure replay of original diagnostics, fixes, runtime streams, independent capability controls, report artifacts and frozen baseline; no program executed."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--allow-development", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify(args.output, args.bootstrap_output, args.archive, args.allow_development)
    except (OSError, ValueError, KeyError, TypeError, gate.Outcome) as error:
        result = {"schema": "yavo-spec-retirement-verification/1", "status": "failed", "error": str(error)}
    gate.support.save(args.archive.with_suffix(args.archive.suffix + ".verification.json"), result)
    print(json.dumps(result))
    return 0 if result["status"] in ("passed", "development-passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

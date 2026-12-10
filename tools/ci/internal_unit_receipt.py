#!/usr/bin/env python3
"""Pure replay of retained fix/process predicates, bound to the completed Full job."""
import argparse
import hashlib
import json
from pathlib import Path

import selfhost_fix_snapshot
import selfhost_verify

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "yavo-internal-cli-contracts-verification/1"
RETIREMENT_GATES = {"spec-retirement", "semantic-retirement", "runtime-retirement", "target-retirement",
                    "execution-retirement", "filesystem-retirement", "p0-native", "selfhost-modulelinks"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def normal(path):
    return str(path).replace("\\", "/")


def bind_full(bootstrap_raw, fixture_raw, after_raw, read_bytes):
    bootstrap, fixtures, after = (json.loads(raw) for raw in (bootstrap_raw, fixture_raw, after_raw))
    sha = digest(bootstrap_raw)
    require(bootstrap.get("schema") == "yavo-selfhost-bootstrap/1" and bootstrap.get("status") == "passed"
            and bootstrap.get("validation_tier") == "full-fixtures"
            and bootstrap.get("reference_mode") == "frozen-fixtures"
            and bootstrap.get("self_hosted") is True and bootstrap.get("achieved") == "self-hosted-fixed-point"
            and bootstrap.get("failed") == 0 and bootstrap.get("checks_failed") == 0
            and type(bootstrap.get("total")) is int and bootstrap["total"] > 0
            and bootstrap.get("passed") == bootstrap["total"]
            and len(bootstrap["cases"]) == bootstrap["total"] and "stage0" not in bootstrap["inputs"],
            "internal predicates require a complete source-free Full bootstrap")
    checks = {row["id"]: row for row in bootstrap["checks"]}
    require(len(checks) == len(bootstrap["checks"])
            and all(checks.get(name, {}).get("passed") is True for name in
                    ("inputs_unchanged_during_run", "self_compilation_fixed_point", "stage3_binary_reproduces_stage2")),
            "internal predicates require the original fixed-point and unchanged-input checks")
    require(fixtures.get("schema") == "yavo-full-fixtures-verification/1" and fixtures.get("status") == "passed"
            and fixtures.get("bootstrap_receipt_sha256") == sha
            and fixtures.get("manifest_sha256") == bootstrap["inputs"]["manifest_sha256"]
            and fixtures.get("cases") == bootstrap["total"], "full fixture reader binding differs")
    require(after.get("phase") == "after" and after.get("validation_tier") == "full-fixtures"
            and after.get("reference_mode") == "frozen-fixtures" and after.get("receipt_sha256") == sha
            and after.get("full_fixtures_verification_sha256") == digest(fixture_raw)
            and after.get("stage0_source_tree_present") is False
            and set(after.get("command_lookup", {})) == {"cargo", "rustc", "rustup", "yavo"}
            and all(value is None for value in after["command_lookup"].values())
            and set(after.get("retired_product_contracts", {})) == RETIREMENT_GATES
            and all(row.get("bootstrap_receipt_sha256") == sha for row in after["retired_product_contracts"].values()),
            "completed source-free Full environment does not bind all eight retirement gates")
    stage1 = bootstrap["inputs"]["subset_compiler"]
    stage2_path = normal(bootstrap["work"]) + "/stages/stage2/yavo-selfhost" + (".exe" if normal(stage1["path"]).endswith(".exe") else "")
    require(normal(stage1["path"]) != stage2_path, "the two bootstrap roles share an executable path")
    producers = {}
    for role, path, expected in (("stage1", stage1["path"], stage1["sha256"]),
                                 ("stage2", stage2_path, bootstrap["stages"]["stage2_sha256"])):
        raw = read_bytes(path)
        require(digest(raw) == expected, "actual bootstrap producer bytes changed: " + role)
        producers[role] = {"path": normal(path), "sha256": expected, "bytes": len(raw)}
    fixed_c = bootstrap["stages"]["stage2_c"]
    fixed_c_raw = read_bytes(normal(bootstrap["work"]) + "/stages/stage2/yavo-selfhost.c")
    require(len(fixed_c_raw) == fixed_c["bytes"] and digest(fixed_c_raw) == fixed_c["sha256"], "actual fixed-point C changed")
    return bootstrap, producers


def bind_cli(report, name, bootstrap, bootstrap_sha, producers):
    require(report.get("schema") == "yavo-selfhost-" + name + "/1" and report.get("status") == "passed",
            "internal predicate producer is incomplete: " + name)
    bound = report.get("bootstrap", {})
    require(bound.get("receipt_sha256") == bootstrap_sha and bound.get("reference_mode") == "frozen-fixtures"
            and bound.get("bundle") == bootstrap["inputs"]["compiler_bundle"]
            and bound.get("zig") == bootstrap["inputs"]["zig"]
            and bound.get("full_fixtures", {}).get("cases") == bootstrap["total"]
            and normal(bound.get("fixed_c", "")) == normal(bootstrap["work"]) + "/stages/stage2/yavo-selfhost.c"
            and set(report.get("producers", {})) == {"stage1", "stage2"}, "CLI receipt does not bind the same complete Full: " + name)
    for role, expected in producers.items():
        actual = report["producers"][role]
        require(normal(actual["path"]) == expected["path"] and actual["sha256"] == expected["sha256"]
                and actual["bytes"] == expected["bytes"], "CLI bootstrap role or binary identity changed: " + name + "/" + role)


def capture_product_links(report, read_bytes):
    """Streams must be the actual product files, not separate lookalike payloads."""
    controls = report["capture_limit_controls"]
    require(set(controls) == {"stage1", "stage2"}, "capture matrix lost a Full producer")
    for item in controls.values():
        for run in item["runs"]:
            for name in ("stdout", "stderr"):
                require(run["streams"][name] == run["products"]["tests." + name], "capture stream was detached from its product file")
            require(run["report"] == run["products"]["report.json"], "capture report was detached from its product file")
            product = json.loads(read_bytes(run["report"]["path"]))
            require(normal(product["report_path"]) == normal(run["report"]["path"]), "capture product reported a different report path")


def verify(bootstrap_raw, fixture_raw, after_raw, verify_raw, fix_raw, read_bytes=None):
    """A supplied callback may read original paths from ZIPs; no archived code runs."""
    read_bytes = read_bytes or (lambda path: Path(path).read_bytes())
    bootstrap, producers = bind_full(bootstrap_raw, fixture_raw, after_raw, read_bytes)
    sha = digest(bootstrap_raw)
    verify_report, fix_report = json.loads(verify_raw), json.loads(fix_raw)
    for name, report in (("verify", verify_report), ("fix", fix_report)):
        bind_cli(report, name, bootstrap, sha, producers)
    capture_product_links(verify_report, read_bytes)
    capture = selfhost_verify.replay_capture_limit_controls(verify_report, read_bytes)
    require(capture.get("schema") == "yavo-process-capture-verification/1" and capture.get("status") == "passed"
            and [(row["producer"], row["case"], row["passed"]) for row in capture["cases"]] ==
                [(role, case, True) for role in ("stage1", "stage2") for case in ("truncated-stderr", "truncated-both")],
            "capture replay has an incomplete original predicate matrix")
    require(set(fix_report.get("snapshot_evidence", {})) == {"stage1", "stage2"}, "snapshot matrix lost a Full producer")
    snapshot = selfhost_fix_snapshot.replay_snapshot_evidence(fix_report, read_bytes)
    require(snapshot.get("schema") == "yavo-fix-snapshot-verification/1" and snapshot.get("status") == "passed"
            and set(snapshot.get("producers", {})) == {"stage1", "stage2"}, "snapshot replay has an incomplete producer matrix")
    return {"schema": SCHEMA, "status": "passed", "formal": True, "reference_mode": "frozen-fixtures",
            "bootstrap_receipt_sha256": sha, "full_fixture_verification_sha256": digest(fixture_raw),
            "environment_after_sha256": digest(after_raw), "full_fixture_cases": bootstrap["total"],
            "verify_receipt_sha256": digest(verify_raw), "fix_receipt_sha256": digest(fix_raw),
            "producers": producers, "process_capture": capture, "fix_snapshot": snapshot,
            "scope": "Retained fix snapshot and process capture predicates only; fix edit vectors are qualified by semantic-retirement. Historical private APIs and registered helper declarations are not counted as executed assertions."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, default=ROOT / "compiler/target/ci/selfhost")
    parser.add_argument("--environment-after", type=Path, default=ROOT / "compiler/target/ci/core-environment-after.json")
    parser.add_argument("--verify-output", type=Path, default=ROOT / "compiler/target/ci/selfhost-verify")
    parser.add_argument("--fix-output", type=Path, default=ROOT / "compiler/target/ci/selfhost-fix")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/internal-units-verification.json")
    args = parser.parse_args()
    result = verify((args.bootstrap_output / "receipt.json").read_bytes(),
                    (args.bootstrap_output / "full-fixtures-verification.json").read_bytes(),
                    args.environment_after.read_bytes(), (args.verify_output / "receipt.json").read_bytes(),
                    (args.fix_output / "receipt.json").read_bytes())
    result["reader_inputs"] = {str(path.relative_to(ROOT)): digest(path.read_bytes()) for path in
                              (Path(__file__).resolve(), Path(selfhost_fix_snapshot.__file__).resolve(),
                               ROOT / "tools/ci/selfhost_fix_snapshot_evidence.py", Path(selfhost_verify.__file__).resolve())}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Fail closed if a retired compiler source or implicit Rust entry returns."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
TEST_INVENTORY_SHA256 = "0cb8aca889ef714fadb07a63f926d7badcd8ae7aad9dc0f8c9d6ff64b3a770e6"


def coverage(root=ROOT):
    """Bind every archived test declaration to a concrete, still-present consumer."""
    archive = json.loads((root / "tools/ci/rust-archive.json").read_bytes())
    report = json.loads((root / "tools/ci/rust-retirement-coverage.json").read_bytes())
    if report.get("schema") != "yavo-rust-retirement-coverage/1" or report.get("source_commit") != archive["commit"]:
        raise ValueError("coverage ledger is not bound to the archived compiler")
    entries = report["entries"]
    ids = sorted(row["id"] for row in entries)
    if len(ids) != 180 or len(set(ids)) != 180 or hashlib.sha256("\n".join(ids).encode()).hexdigest() != TEST_INVENTORY_SHA256:
        raise ValueError("coverage ledger omitted or replaced an original test declaration")
    archived = {row["path"]: row for row in archive["files"]}
    sources = {row["path"]: row for row in report["source_files"]}
    expected_sources = {path for path in archived if path.startswith("compiler/tests/")}
    if set(sources) != expected_sources or len(sources) != 23:
        raise ValueError("coverage source inventory differs from the 22 test files and common helper")
    for path, source in sources.items():
        if any(source[key] != archived[path][key] for key in ("sha256", "bytes")):
            raise ValueError("coverage original source identity changed: " + path)
    allowed = {"original-contract-implemented", "predicates-implemented", "predicate-preserving-reimplementation",
               "explicit-contract-disposition", "historical-manual"}
    ignored = []
    for row in entries:
        original = row["original"]
        path = original["path"]
        if (path not in sources or original["commit"] != archive["commit"]
                or original["file_sha256"] != sources[path]["sha256"]
                or original["git_blob"] != sources[path]["git_blob"]
                or row["id"] != Path(path).stem + "::" + original["function"]):
            raise ValueError("coverage declaration identity changed: " + row["id"])
        if row["mapping_status"] not in allowed or row.get("gaps"):
            raise ValueError("original assertion remains unmapped: " + row["id"])
        if not row.get("assertions") or not row.get("gates"):
            raise ValueError("coverage entry has no predicate or consumer: " + row["id"])
        for gate in row["gates"]:
            target = (root / gate).resolve()
            if not target.is_relative_to(root.resolve()) or not target.is_file():
                raise ValueError("coverage consumer is missing: " + gate)
        if row["mapping_status"] in ("explicit-contract-disposition", "historical-manual") and not row.get("disposition"):
            raise ValueError("historical assertion disposition is absent: " + row["id"])
        if original["always_ignored"]:
            ignored.append(row["id"])
    if ignored != ["p0::conformance_report"]:
        raise ValueError("original ignored-test disposition changed")
    counts = dict(sorted(Counter(row["mapping_status"] for row in entries).items()))
    summary = report["summary"]
    if (summary["declarations"] != 180 or summary["active_on_linux_x86_64"] != 179
            or summary["always_ignored"] != 1 or summary["status_counts"] != counts):
        raise ValueError("coverage summary differs from its complete entries")
    return {"declarations": 180, "active_on_linux_x86_64": 179, "always_ignored": 1,
            "inventory_sha256": TEST_INVENTORY_SHA256, "status_counts": counts, "unmapped": 0,
            "qualification": "mapping integrity only; native and archive gates qualify execution separately"}


def source_tree(root=ROOT):
    manifest = json.loads((root / "tools/ci/rust-archive.json").read_bytes())
    present = [row["path"] for row in manifest["files"] if (root / row["path"]).exists()]
    present += [str(p.relative_to(root)) for directory in (root / "compiler/src", root / "compiler/tests")
                for p in directory.rglob("*.rs") if str(p.relative_to(root)) not in present]
    if present or (root / "compiler/src").exists():
        raise ValueError("retired Rust compiler files returned: " + repr(present))
    production = (root / ".github/workflows/ci.yml").read_text()
    if re.search(r"(?:^|[\s;&|])(?:cargo|rustc|rustup)(?:\s|$)", production) or "tools/ci/run.py" in production:
        raise ValueError("automatic production workflow invokes historical Rust")
    manual = (root / ".github/workflows/rust-reference.yml").read_text()
    triggers = manual.split("permissions:", 1)[0]
    if "  workflow_dispatch:" not in triggers or re.search(r"^  (?:push|pull_request|schedule|workflow_call|workflow_run):", triggers, re.M):
        raise ValueError("historical Rust reference must be manual only")
    if "ref: " + manifest["commit"] not in manual or "--live-reference --stage0 historical/" not in manual:
        raise ValueError("manual historical source or explicit comparison is not pinned")
    return {"schema": "yavo-rust-source-retirement/1", "status": "passed", "source_commit": manifest["commit"],
            "archive_tag": manifest["tag"], "archived_files": len(manifest["files"]),
            "compiler_source_files_on_main": 0, "retired_paths_present": [],
            "automatic_workflow": "Rust-free", "historical_reference_trigger": "workflow_dispatch"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-source-tree", action="store_true")
    parser.parse_args()
    report = source_tree()
    report["original_test_coverage"] = coverage()
    print(json.dumps(report))

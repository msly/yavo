#!/usr/bin/env python3
"""Fail closed if a retired compiler source or implicit Rust entry returns."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
INTEGRATION_INVENTORY_SHA256 = "0cb8aca889ef714fadb07a63f926d7badcd8ae7aad9dc0f8c9d6ff64b3a770e6"
INTERNAL_INVENTORY_SHA256 = "4034f08f5221d99dc2a89895e6003ecd4347982507b4b12f7fa83ffab0404ca6"
TEST_INVENTORY_SHA256 = "150f3f1e863bcfc73b5e12dc03ebfdc2e0718de6af53686e69d5cf8189370faf"
INTERNAL_DIRECTORY = "tools/ci/rust-retirement-originals/source-units"
INTERNAL_MANIFEST_SHA256 = "aab44c40d89df8f7b7f3d33ce5c86a603c1e07dd50e6ac8b3ef01ff63cecdd13"
INTERNAL_SOURCES = {"compiler/src/" + name + ".rs" for name in ("allocations", "closure_free", "fix", "process")}
FIXTURE_DECLARATION = "process::subprocess_fixture"
# Independently read from the archived Git bytes. Only #[cfg(test)] modules are
# assertion data on main; the retired production implementations stay in Git history.
INTERNAL_EXCERPTS = {
    "allocations": (46965, 47380, 997, "0ac55aff644aebdcfc03f519375c26100f42e9817169e0eb9443193a8199280e", "ba486b612dfa94c9a355b590895ccc147bd1f557"),
    "closure_free": (8612, 11250, 246, "bcdffa1aebc2ae2bc2665b699114b60104e2f612342b686e66763def7d9b9392", "191acc30e521d12beb46f6c05e6f2828e9d40d52"),
    "fix": (12821, 16646, 285, "cffc45e57ada59e8c4a1fe3a41f68127099634efa3ef73ddd2395bf34b40b4b8", "f078e0a140e993bf21ed0bb7fc7d6c78f16a7e8a"),
    "process": (7906, 12494, 217, "a159443d2a9bb10b804b848c53089ce0417b9766e62c66e907c436adffc0e420", "a2b2051e0aa292f7ae0ce7be67f60ed4902cf033"),
}


def inventory_hash(ids):
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()


def internal_declarations(root, archive):
    """Read frozen assertion excerpts; a test-directory-only inventory is incomplete."""
    manifest_raw = (root / INTERNAL_DIRECTORY / "manifest.json").read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != INTERNAL_MANIFEST_SHA256:
        raise ValueError("internal source manifest identity changed")
    manifest = json.loads(manifest_raw)
    if manifest.get("source_commit") != archive["commit"]:
        raise ValueError("internal test source commit changed")
    archived = {row["path"]: row for row in archive["files"] if row["path"].startswith("compiler/src/")}
    scanned = {row["path"]: row for row in manifest["source_scan"]}
    if set(scanned) != set(archived) or len(manifest["source_scan"]) != 18:
        raise ValueError("internal source scan must cover all 18 archived compiler modules")
    for path, row in scanned.items():
        if any(row[key] != archived[path][key] for key in ("bytes", "sha256")):
            raise ValueError("internal source scan identity changed: " + path)
    files = manifest["files"]
    if len(files) != 4 or {row["path"] for row in files} != INTERNAL_SOURCES:
        raise ValueError("internal original source copies are incomplete")
    expected_names = {"manifest.json"} | {name + ".tests.txt" for name in INTERNAL_EXCERPTS}
    if {path.name for path in (root / INTERNAL_DIRECTORY).iterdir()} != expected_names:
        raise ValueError("internal assertion directory must not contain retired production implementations")
    result = {}
    header = re.compile(r"(?m)^(?P<attrs>(?:[ \t]*#\[[^\r\n]*\][ \t]*\r?\n)+)[ \t]*fn[ \t]+(?P<function>[A-Za-z_][A-Za-z0-9_]*)[ \t]*\(")
    for file in files:
        path = file["path"]
        stem = Path(path).stem
        base, limit, first_line, expected_sha, blob = INTERNAL_EXCERPTS[stem]
        excerpt = file["test_excerpt"]
        expected_copy = INTERNAL_DIRECTORY + "/" + stem + ".tests.txt"
        if (excerpt["copy_path"] != expected_copy or excerpt["start"] != base or excerpt["end"] != limit
                or excerpt["bytes"] != limit - base or excerpt["sha256"] != expected_sha):
            raise ValueError("internal original source copy path changed: " + path)
        raw = (root / expected_copy).read_bytes()
        if (len(raw) != limit - base or hashlib.sha256(raw).hexdigest() != expected_sha
                or any(file[key] != scanned[path][key] for key in ("bytes", "sha256", "git_blob"))
                or blob != file["git_blob"]):
            raise ValueError("internal original source bytes changed: " + path)
        text = raw.decode("utf-8")
        actual = {}
        for match in header.finditer(text):
            attrs = [line.strip() for line in match.group("attrs").splitlines()]
            if "#[test]" not in attrs:
                continue
            function = match.group("function")
            ident = Path(path).stem + "::" + function
            line = text.count("\n", 0, match.start("function")) + first_line
            actual[ident] = (function, line, attrs)
        declarations = file["declarations"]
        if (len(declarations) != len(actual) or {row["id"] for row in declarations} != set(actual)
                or sorted(scanned[path]["tests"]) != sorted(actual)):
            raise ValueError("internal source declarations omitted or replaced: " + path)
        for row in declarations:
            ident = row["id"]
            if (row["function"], row["line"], row["attributes"]) != actual[ident]:
                raise ValueError("internal declaration name, location or attributes changed: " + ident)
            start, end = row["declaration_start"] - base, row["declaration_end"] - base
            body_start, body_end = row["body_start"] - base, row["body_end"] - base
            if not (0 <= start < body_start < body_end == end <= len(raw)):
                raise ValueError("internal declaration byte range changed: " + ident)
            if (raw[body_start:body_start + 1] != b"{" or raw[end - 1:end] != b"}"
                    or hashlib.sha256(raw[start:end]).hexdigest() != row["declaration_sha256"]):
                raise ValueError("internal declaration bytes changed: " + ident)
            expected_role = "registered-subprocess-fixture" if ident == FIXTURE_DECLARATION else "assertion-test"
            if row["role"] != expected_role:
                raise ValueError("internal declaration fixture role changed: " + ident)
            result[ident] = {**row, "path": path, "file_sha256": file["sha256"], "git_blob": blob}
    if (any(row["tests"] for path, row in scanned.items() if path not in INTERNAL_SOURCES)
            or len(result) != 15 or inventory_hash(result) != INTERNAL_INVENTORY_SHA256):
        raise ValueError("internal test inventory differs from the complete archived source scan")
    return result


def coverage(root=ROOT):
    """Bind every archived test declaration to a concrete, still-present consumer."""
    archive = json.loads((root / "tools/ci/rust-archive.json").read_bytes())
    report = json.loads((root / "tools/ci/rust-retirement-coverage.json").read_bytes())
    if report.get("schema") != "yavo-rust-retirement-coverage/1" or report.get("source_commit") != archive["commit"]:
        raise ValueError("coverage ledger is not bound to the archived compiler")
    entries = report["entries"]
    ids = sorted(row["id"] for row in entries)
    if len(ids) != 195 or len(set(ids)) != 195 or inventory_hash(ids) != TEST_INVENTORY_SHA256:
        raise ValueError("coverage ledger omitted or replaced an original test declaration")
    internal = internal_declarations(root, archive)
    integration_ids = [row["id"] for row in entries if row["original"]["path"].startswith("compiler/tests/")]
    if len(integration_ids) != 180 or inventory_hash(integration_ids) != INTEGRATION_INVENTORY_SHA256:
        raise ValueError("original integration inventory changed while adding internal declarations")
    archived = {row["path"]: row for row in archive["files"]}
    sources = {row["path"]: row for row in report["source_files"]}
    expected_sources = {path for path in archived if path.startswith("compiler/tests/")} | INTERNAL_SOURCES
    if set(sources) != expected_sources or len(report["source_files"]) != 27:
        raise ValueError("coverage source inventory differs from 22 integration files, four internal modules and one helper")
    for path, source in sources.items():
        if any(source[key] != archived[path][key] for key in ("sha256", "bytes")):
            raise ValueError("coverage original source identity changed: " + path)
    allowed = {"original-contract-implemented", "predicates-implemented", "predicate-preserving-reimplementation",
               "explicit-contract-disposition", "historical-manual", "supporting-fixture"}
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
        if path in INTERNAL_SOURCES:
            declaration = internal[row["id"]]
            for key in ("function", "line", "attributes", "declaration_sha256", "role"):
                if original[key] != declaration[key]:
                    raise ValueError("coverage internal declaration differs from original bytes: " + row["id"])
            if original["always_ignored"] or original["platform_attributes"] != [attr for attr in declaration["attributes"] if attr.startswith("#[cfg(")]:
                raise ValueError("coverage internal platform or ignore attributes changed: " + row["id"])
        if (row["mapping_status"] == "supporting-fixture") != (row["id"] == FIXTURE_DECLARATION):
            raise ValueError("subprocess helper cannot be counted as an independent assertion test")
        if (row["id"].startswith("closure_free::") or row["id"] == "fix::candidate_checks_do_not_pollute_original_compilation_type_tables") and row["mapping_status"] != "historical-manual":
            raise ValueError("retired private API assertions cannot be replaced by related product examples")
        if row["mapping_status"] in ("historical-manual", "supporting-fixture") and row.get("validation", {}).get("formal_full_qualified") is True:
            raise ValueError("historical APIs and helper declarations cannot claim current Full execution")
        if not row.get("assertions") or not row.get("gates"):
            raise ValueError("coverage entry has no predicate or consumer: " + row["id"])
        for gate in row["gates"]:
            target = (root / gate).resolve()
            if not target.is_relative_to(root.resolve()) or not target.is_file():
                raise ValueError("coverage consumer is missing: " + gate)
        if row["mapping_status"] in ("explicit-contract-disposition", "historical-manual", "supporting-fixture") and not row.get("disposition"):
            raise ValueError("historical assertion disposition is absent: " + row["id"])
        if original["always_ignored"]:
            ignored.append(row["id"])
    if ignored != ["p0::conformance_report"]:
        raise ValueError("original ignored-test disposition changed")
    counts = dict(sorted(Counter(row["mapping_status"] for row in entries).items()))
    summary = report["summary"]
    if (summary["declarations"] != 195 or summary["active_on_linux_x86_64"] != 194
            or summary["integration_declarations"] != 180 or summary["internal_declarations"] != 15
            or summary["registered_helpers_without_independent_assertions"] != 1
            or summary["test_source_files"] != 26 or summary["helper_source_files"] != 1
            or summary["always_ignored"] != 1 or summary["status_counts"] != counts):
        raise ValueError("coverage summary differs from its complete entries")
    return {"declarations": 195, "integration_declarations": 180, "internal_declarations": 15,
            "active_on_linux_x86_64": 194, "always_ignored": 1,
            "registered_helpers_without_independent_assertions": 1,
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

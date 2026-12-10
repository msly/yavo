#!/usr/bin/env python3
"""Assemble the delivery index only after the official run and audits finish."""
import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.cwd()
RUN = 48527428018
HEAD = "415faae8a563affb0be0e222987b5d691c2e36bd"
DAY = "2026-12-10"
VALIDATION = ROOT / "compiler/validation"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def identity(path):
    data = path.read_bytes()
    return {"path": path.relative_to(ROOT).as_posix(), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def unwrap(value):
    return value.get("response", value) if isinstance(value, dict) else value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default_metadata = ROOT / "build/full103-current-system-audit/final-metadata.json"
    if not default_metadata.is_file():
        default_metadata = VALIDATION / f"full103-ci-metadata-{DAY}.json"
    parser.add_argument("--metadata", type=Path, default=default_metadata)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "build/full103-delivery")
    options = parser.parse_args()
    metadata_path = options.metadata.resolve()
    output_dir = options.output_dir.resolve()
    metadata = read(metadata_path)
    run = unwrap(metadata["run"])
    jobs_response = unwrap(metadata["jobs"])
    artifacts_response = unwrap(metadata["artifacts"])
    jobs = jobs_response["jobs"] if isinstance(jobs_response, dict) else jobs_response
    artifacts = artifacts_response["artifacts"] if isinstance(artifacts_response, dict) else artifacts_response
    assert run["id"] == RUN and run["head_sha"] == HEAD
    assert run["status"] == "completed" and run["conclusion"] == "success", run
    assert len(jobs) == 14 and all(j["status"] == "completed" for j in jobs)
    assert Counter(j["conclusion"] for j in jobs) == {"success": 13, "skipped": 1}
    assert [j["name"] for j in jobs if j["conclusion"] == "skipped"] == ["Isolated paired performance"]
    jobs_by_name = {j["name"]: j for j in jobs}
    official = {a["id"]: a for a in artifacts}
    audits = []
    platforms = {}
    audited_ids = []
    for slug, label, platform in [
        ("linux", "Linux x86_64", "ubuntu-24.04"),
        ("windows", "Windows x86_64", "windows-2025"),
        ("macos", "macOS arm64", "macos-15"),
    ]:
        path = VALIDATION / f"full103-{slug}-archive-audit-{DAY}.json"
        audit = read(path)
        assert audit["run_id"] == RUN and audit["head_sha"] == HEAD
        assert audit["platform"] == platform
        assert audit["status"] == "passed_with_explicit_evidence_limits"
        full = audit["full_fixtures"]
        assert full["cases"] == 2241
        assert full["counts"] == {"frontend_checks": 4482, "rejected_exports": 5124,
                                  "accepted_exports": 2880, "native_executions": 1920}
        assert full["stage2_c"] == full["stage3_c"]
        assert full["stage2_binary"] == full["stage3_binary"]
        assert len(full["checks"]) == 14 and set(full["checks"].values()) == {"passed"}
        assert not full["before"]["stage0_source_tree_present"]
        assert not full["after"]["stage0_source_tree_present"]
        assert not any(full["before"]["command_lookup"].values())
        assert not any(full["after"]["command_lookup"].values())
        for archive in audit["archives"]:
            actual = official[archive["id"]]
            for field in ["name", "digest", "size_in_bytes"]:
                assert archive[field] == actual[field], (platform, field)
            assert actual["workflow_run"]["head_sha"] == HEAD
            assert actual["workflow_run"]["id"] == RUN
            assert archive["zip_crc_checked"]
            audited_ids.append(archive["id"])
        selected_jobs = {}
        for prefix in ["Native Core", "Source-free Full", "Rust reference"]:
            job = jobs_by_name[prefix + " " + label]
            assert job["conclusion"] == "success"
            selected_jobs[prefix] = {k: job[k] for k in ["id", "name", "html_url", "conclusion", "started_at", "completed_at"]}
        platforms[slug] = {
            "ci_platform": audit["platform"], "jobs": selected_jobs,
            "archive_audit": identity(path), "bootstrap_receipt_sha256": full["bootstrap_sha256"],
            "complete_semantic_cases": full["cases"], "semantic_counts": full["counts"],
            "auxiliary_checks": 14, "rust_tools_stage0_and_compiler_source_absent_before_and_after": True,
            "final_environment": full["after"],
            "raw_command_records_bound": audit["raw_command_records_bound"],
            "actual_identity_bindings": audit["actual_identity_bindings"],
            "native_raw_cli": audit["native_raw_cli"],
            "native_summary_cli": audit["native_summary_cli"],
        }
        audits.append(identity(path))
    sanitizer_path = VALIDATION / f"full103-linux-sanitizer-archive-{DAY}.json"
    sanitizer = read(sanitizer_path)
    assert sanitizer["run_id"] == RUN and sanitizer["source_revision"] == HEAD
    assert sanitizer["status"] == "payload_audit_passed_formal_reader_passed"
    artifact = sanitizer["official_artifact"]
    for field in ["name", "digest", "size_in_bytes"]:
        assert artifact[field] == official[artifact["id"]][field]
    audited_ids.append(artifact["id"])
    assert len(audited_ids) == len(set(audited_ids)) == 7
    audits.append(identity(sanitizer_path))
    historical = []
    for stem in ["full103-preflight", "full103-local-sourcefree", "full103-prior-ci",
                 "cache100-archive-audit", "data101-archive-audit", "system102-archive-audit"]:
        historical.append(identity(VALIDATION / f"{stem}-{DAY}.json"))
    output_dir.mkdir(parents=True, exist_ok=True)
    retained_metadata = output_dir / f"full103-ci-metadata-{DAY}.json"
    retained_metadata.write_bytes(metadata_path.read_bytes())
    report = {
        "schema": "yavo-full103-delivery/1", "phase_b_batch": 44,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "date_asia_shanghai": DAY, "implementation_commit": HEAD,
        "status": "qualified_source_free_full_with_retained_automatic_rust_reference",
        "ci": {k: run[k] for k in ["id", "html_url", "head_sha", "head_branch", "event", "status", "conclusion", "created_at", "updated_at"]},
        "job_counts": {"success": 13, "skipped": 1, "failed": 0},
        "expected_skip": "Isolated paired performance",
        "platforms": platforms, "linux_sanitizers": sanitizer["packages"],
        "current_payload_audits": audits, "current_payload_audited_artifact_ids": sorted(audited_ids),
        "audit_reader_provenance": identity(VALIDATION / "full103-audit-tools/reader-provenance.json"),
        "delivery_index_generator": identity(Path(__file__).resolve()),
        "macos_download_transport_evidence": identity(VALIDATION / f"full103-macos-download-transfers-{DAY}.json"),
        "other_artifacts": {"scope": "Official metadata plus CI production/readback result; payloads not independently downloaded in this batch audit", "ids": sorted(set(official) - set(audited_ids))},
        "historical_and_local_evidence": historical,
        "official_metadata": identity(retained_metadata),
        "jobs": [{k: job[k] for k in ["id", "name", "html_url", "status", "conclusion", "started_at", "completed_at"]} for job in jobs],
        "artifacts": [{k: artifact[k] for k in ["id", "name", "digest", "size_in_bytes", "expired", "expires_at"]} for artifact in artifacts],
        "coverage_limits": [
            "The product Source-free Full and Native Core paths have no Rust tools, stage0 binary or compiler/src; the workflow still automatically runs separate Rust reference jobs.",
            "Rust compiler source remains in the repository until remaining product-exclusive runtime, fault, target and process tests are migrated or explicitly retired.",
            "Full fixture and nine CLI archive audits inspect recorded process evidence and actual bytes; they do not rerun downloaded executables.",
            "verify/fix/allocations are summary-based archives, and deleted process temporary logs, historical inode/FIFO timing and external Zig tool bytes are not reconstructed.",
            "Sanitizer qualification is Linux-only. Performance was not requested by the policy and remains skipped.",
            "The failed batch42/43 run retains its failed conclusion; successful specialist steps and current fixed qualification are recorded separately.",
        ],
        "next_work": "Map and migrate remaining exclusive runtime/concurrent-I/O, fault-injection, arena, target and process coverage before making live Rust comparison manual and removing compiler/src.",
    }
    path = output_dir / f"full103-delivery-{DAY}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(identity(path), ensure_ascii=False))


if __name__ == "__main__":
    main()

"""Normalize expectation labels and cross-bind already audited Linux evidence.

Does not alter any acceptance result or read/execute archived executable code.
"""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

root = Path.cwd()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output-dir", type=Path, default=root / "build/full103-current-full-audit")
parser.add_argument("--sanitizer-audit", type=Path, default=root / "build/full103-current-system-audit/audit.json")
args = parser.parse_args()
out = args.output_dir.resolve()
path = out / "ubuntu-24.04-audit.json"
report = json.loads(path.read_bytes())
assert report["status"] == "passed_with_explicit_evidence_limits"
claims = report["unresolved_relative_identity_claims"]
if claims:
    assert all("/expected/" in key for key in claims)
    report["oracle_expectation_identity_claims"] = {
        "count": len(claims),
        "index_sha256": hashlib.sha256(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "scope": "frozen expected JSON source fields checked by the stream oracle; not assertions about final filesystem paths"}
    report["unresolved_relative_identity_claims"] = {}
system_path = args.sanitizer_audit.resolve()
system_bytes = system_path.read_bytes()
system = json.loads(system_bytes)
assert system["source_revision"] == report["head_sha"]
assert system["run_id"] == report["run_id"]
assert system["bootstrap_receipt_sha256"] == report["full_fixtures"]["bootstrap_sha256"]
assert system["final_environment_sanitizers_hash_bound"] is True
archive = next(item for item in report["archives"] if item["name"].startswith("full-fixtures-"))
with zipfile.ZipFile(out / (archive["name"] + ".zip")) as z:
    environment = z.read("core-environment-after.json")
assert hashlib.sha256(environment).hexdigest() == system["final_environment_receipt_sha256"]
report["cross_archive_bootstrap_binding"] = {
    "sanitizer_audit": str(system_path.relative_to(root)) if system_path.is_relative_to(root) else str(system_path),
    "sanitizer_audit_sha256": hashlib.sha256(system_bytes).hexdigest(),
    "sanitizer_official_artifact_id": system["official_artifact"]["id"],
    "bootstrap_receipt_sha256": system["bootstrap_receipt_sha256"],
    "identical_final_environment_sha256": system["final_environment_receipt_sha256"],
    "same_producer_and_final_environment": True}
report["linux_job"] = system["linux_job"]
report["report_finalizer_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"status": report["status"], "path": str(path), "bytes": path.stat().st_size,
                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                  "native_cases": sum(x["cases"] for x in report["native_raw_cli"].values()),
                  "native_oracle_rows": sum(x["observable_rows_rechecked"] for x in report["native_raw_cli"].values()),
                  "native_raw_commands": sum(x["raw_commands_bound"] for x in report["native_raw_cli"].values()),
                  "raw_commands": report["raw_command_records_bound"],
                  "identity_bindings": report["actual_identity_bindings"],
                  "bootstrap_auxiliary": report["bootstrap_auxiliary"],
                  "missing_relative": len(report["unresolved_relative_identity_claims"])}))

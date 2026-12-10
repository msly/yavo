#!/usr/bin/env python3
"""Prepare a hosted Core job and attest its actual environment in subsequent steps."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/seed"))
import seed


def inspect(root, environment, *, require_source_free=False):
    path_key = next(key for key in environment if key.upper() == "PATH")
    entries = environment[path_key].split(os.pathsep)
    if any(not Path(entry).is_absolute() for entry in entries):
        raise ValueError("relative entry in Core PATH can resolve differently in a child working directory")
    found = {name: shutil.which(name, path=environment[path_key])
             for name in (*seed.RUST_TOOLS, "yavo")}
    if any(found.values()):
        raise ValueError("Rust or an external yavo is on the Core PATH: " + str(found))
    configured = [name for name in ("RUSTC", "RUSTUP_HOME", "CARGO_HOME", "RUSTUP_TOOLCHAIN", "CARGO_TARGET_DIR")
                  if environment.get(name)]
    if configured:
        raise ValueError("Rust configuration still active: " + ", ".join(configured))
    target = root / "compiler/target"
    candidates = [target / profile / name for profile in ("debug", "release")
                  for name in ("yavo", "yavo.exe")]
    candidates.extend(p for profile in ("debug", "release") for name in ("yavo", "yavo.exe")
                      for p in target.glob("*/" + profile + "/" + name))
    for path in candidates:
        if path.exists():
            raise ValueError("a stage0 binary is present: " + str(path))
    source_present = os.path.lexists(root / "compiler/src")
    if require_source_free and source_present:
        raise ValueError("Rust stage0 source tree is present: compiler/src")
    if require_source_free and (root / "tools/ci/rust-archive.json").is_file():
        archived = json.loads((root / "tools/ci/rust-archive.json").read_bytes())
        returned = [r["path"] for r in archived["files"] if (root / r["path"]).exists()]
        if returned:
            raise ValueError("retired Rust compiler or harness files are present: " + repr(returned))
    return {"stage0_source_tree_present": source_present, "command_lookup": found, "stage0_paths_checked": [str(p.relative_to(root)) for p in candidates]}


def check_receipt(path, tier="core"):
    raw = path.read_bytes()
    receipt = json.loads(raw)
    if (receipt["status"] != "passed" or receipt["validation_tier"] != tier or
            receipt.get("reference_mode") != "frozen-fixtures" or "stage0" in receipt["inputs"]):
        raise ValueError(f"expected a successful {tier} receipt using frozen fixtures without a stage0 input")
    ids = sorted(case["id"] for case in receipt["cases"])
    selection = hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()
    summary = {"validation_tier": tier, "reference_mode": receipt["reference_mode"],
               "receipt_sha256": hashlib.sha256(raw).hexdigest(), "case_ids_sha256": selection,
               "cases_passed": receipt["passed"], "cases_total": receipt["total"],
               "checks_passed": receipt["checks_passed"]}
    if tier == "full-fixtures":
        evidence = (path.parent / "full-fixtures-verification.json").read_bytes()
        verified = json.loads(evidence)
        if (verified.get("schema") != "yavo-full-fixtures-verification/1"
                or verified.get("status") != "passed"
                or verified.get("bootstrap_receipt_sha256") != summary["receipt_sha256"]
                or verified.get("manifest_sha256") != receipt["inputs"]["manifest_sha256"]
                or verified.get("cases") != receipt["total"]):
            raise ValueError("complete semantic verification does not match this bootstrap")
        summary["full_fixtures_verification_sha256"] = hashlib.sha256(evidence).hexdigest()
    return summary


def check_applications(output, bootstrap_sha):
    producer_bytes = (output / "receipt.json").read_bytes()
    evidence = (output / "full-applications-verification.json").read_bytes()
    producer, verified = json.loads(producer_bytes), json.loads(evidence)
    producer_sha = hashlib.sha256(producer_bytes).hexdigest()
    if (producer.get("schema") != "yavo-frozen-applications/1" or producer.get("status") != "passed"
            or producer.get("reference_mode") != "frozen-fixtures" or producer.get("bootstrap_receipt_sha256") != bootstrap_sha
            or verified.get("schema") != "yavo-frozen-applications-verification/1" or verified.get("status") != "passed"
            or verified.get("bootstrap_receipt_sha256") != bootstrap_sha
            or verified.get("application_receipt_sha256") != producer_sha):
        raise ValueError("application verification does not match the completed frozen bootstrap and application receipts")
    return {"application_receipt_sha256": producer_sha,
            "application_verification_sha256": hashlib.sha256(evidence).hexdigest()}


def check_test_summary(output, archive, bootstrap_sha):
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    witness = archive.with_suffix(archive.suffix + ".verification.json").read_bytes()
    proof = json.loads(witness)
    metadata = archive.with_suffix(archive.suffix + ".json").read_bytes()
    package = json.loads(metadata)
    h = lambda data: hashlib.sha256(data).hexdigest()
    with archive.open("rb") as source:
        archive_sha = hashlib.file_digest(source, "sha256").hexdigest()
    if (report.get("schema") != "yavo-test-summary-acceptance/1"
            or report.get("status") != "passed" or report.get("reference_mode") != "frozen-fixtures"
            or report.get("producer") != "stage1" or report.get("bootstrap_receipt_sha256") != bootstrap_sha
            or proof.get("schema") != "yavo-test-summary-verification/1" or proof.get("status") != "passed"
            or proof.get("producer") != "stage1" or proof.get("bootstrap_receipt_sha256") != bootstrap_sha
            or proof.get("application_receipt_sha256") != h(raw)
            or proof.get("package", {}).get("metadata_sha256") != h(metadata)
            or proof.get("package", {}).get("sha256") != archive_sha or package.get("sha256") != archive_sha):
        raise ValueError("test-summary verification does not match the bootstrap, CLI receipt and package")
    return {"test_summary_receipt_sha256": h(raw), "test_summary_verification_sha256": h(witness),
            "test_summary_archive_sha256": archive_sha}


def check_digest(output, bootstrap_sha):
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    runs = report.get("runs", [])
    roles = [(row.get("frontend"), row.get("mode")) for row in runs]
    checks = report.get("checks", [])
    if (report.get("schema") != "yavo-selfhost-digest/1" or report.get("status") != "passed"
            or report.get("formal") is not True or report.get("reference_mode") != "frozen-fixtures"
            or report.get("bootstrap", {}).get("receipt_sha256") != bootstrap_sha
            or [row.get("role") for row in report.get("compilers", [])] != ["stage1", "stage2"]
            or report.get("cases") != 46 or report.get("executions") != 184
            or report.get("passed") != 184 or report.get("failed") != 0
            or roles != [(stage, mode) for stage in ("stage1", "stage2") for mode in ("debug", "release")]
            or not all(row.get("passed") == 46 and row.get("alloc_check") is True for row in runs)
            or [row.get("id") for row in checks] != ["complete_bootstrap_producer", "frozen_vector_inventory",
                     "two_frontend_four_product_vectors", "inputs_unchanged_during_run"]
            or not all(row.get("passed") is True for row in checks)
            or report.get("changed_inputs") != []):
        raise ValueError("digest verification does not match the qualified source-free bootstrap")
    underlying = Path(report["underlying"]["receipt"]["path"])
    if not underlying.resolve().is_relative_to(output.resolve()) or not underlying.is_file():
        raise ValueError("digest vector receipt is absent or outside the qualification directory")
    if hashlib.sha256(underlying.read_bytes()).hexdigest() != report["underlying"]["receipt"]["sha256"]:
        raise ValueError("digest vector receipt changed")
    for env in (report["source_free_before"], report["source_free_after"]):
        if env["stage0_source_tree_present"] or any(env["command_lookup"].values()):
            raise ValueError("digest qualification was not source-free")
    return {"digest_receipt_sha256": hashlib.sha256(raw).hexdigest(),
            "digest_vector_receipt_sha256": report["underlying"]["receipt"]["sha256"],
            "digest_vector_executions": 184}


def check_errors(output, archive, bootstrap_sha):
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    witness = archive.with_suffix(archive.suffix + ".verification.json").read_bytes()
    proof = json.loads(witness)
    metadata = archive.with_suffix(archive.suffix + ".json").read_bytes()
    package = json.loads(metadata)
    h = lambda data: hashlib.sha256(data).hexdigest()
    with archive.open("rb") as source:
        archive_sha = hashlib.file_digest(source, "sha256").hexdigest()
    native = 200 if sys.platform == "win32" else 192
    windows = 16 if sys.platform == "win32" else 0
    sanitized = 96 if sys.platform == "linux" else 0
    expected_checks = ["frozen_contracts_and_independent_expectations", "oracle_positive_and_negative_controls",
                       "producer_identity", "original_hexadecimal_source_supported", "allocation_exit_controls",
                       "native_products_and_frozen_scenarios", "windows_native_counterparts", "independent_sanitizers",
                       "isolated_build_cache_cleanup", "inputs_unchanged_during_run"]
    if (report.get("schema") != "yavo-selfhost-errors/1" or report.get("status") != "passed"
            or report.get("reference_mode") != "frozen-fixtures" or report.get("formal") is not True
            or report.get("bootstrap", {}).get("receipt_sha256") != bootstrap_sha
            or [row.get("role") for row in report.get("compilers", [])] != ["stage1", "stage2"]
            or report.get("total_native_executions") != native
            or report.get("windows_counterparts", {}).get("executions") != windows
            or report.get("sanitizers", {}).get("executions") != sanitized
            or report.get("sanitizers", {}).get("status") != ("passed" if sanitized else "not_applicable")
            or [row.get("id") for row in report.get("checks", [])] != expected_checks
            or not all(row.get("passed") is True for row in report["checks"])
            or report.get("changed_inputs") != []
            or proof.get("schema") != "yavo-selfhost-errors-verification/1" or proof.get("status") != "passed"
            or proof.get("reference_mode") != "frozen-fixtures" or proof.get("bootstrap_receipt_sha256") != bootstrap_sha
            or proof.get("application_receipt_sha256") != h(raw)
            or proof.get("native_executions") != native or proof.get("windows_counterpart_executions") != windows
            or proof.get("sanitizer_executions") != sanitized
            or proof.get("cleanup_controls") != 4 or proof.get("oracle_controls") != 6
            or proof.get("package", {}).get("metadata_sha256") != h(metadata)
            or proof.get("package", {}).get("sha256") != archive_sha or package.get("sha256") != archive_sha):
        raise ValueError("standard-error qualification does not match bootstrap, scenarios and archive")
    for env in (report["source_free_before"], report["source_free_after"]):
        if env["stage0_source_tree_present"] or any(env["command_lookup"].values()):
            raise ValueError("standard-error qualification was not source-free")
    return {"errors_receipt_sha256": h(raw), "errors_verification_sha256": h(witness),
            "errors_archive_sha256": archive_sha, "errors_native_executions": native,
            "errors_sanitizer_executions": sanitized}


def check_cache(output, bootstrap_sha):
    raw = (output / "receipt.json").read_bytes()
    r = json.loads(raw)
    roles = ("stage1", "stage2")
    apps = ("csv-check", "dep-index")
    expected = [(stage, app, mode) for stage in roles for app in apps for mode in ("debug", "release")]
    if (r.get("schema") != "yavo-selfhost-cache/1" or r.get("status") != "passed"
            or r.get("formal") is not True or r.get("bootstrap", {}).get("receipt_sha256") != bootstrap_sha
            or [x.get("role") for x in r.get("compilers", [])] != list(roles)
            or [(x.get("stage"), x.get("application"), x.get("mode")) for x in r.get("applications", [])] != expected
            or r.get("builds") != 24 or r.get("control_count") != 32):
        raise ValueError("cache qualification has wrong producers or incomplete matrix")
    for row in r["applications"]:
        measurements = row["measurements"]
        if ([x["phase"] for x in measurements] != ["cold", "unchanged", "edited"]
                or [x["cache_classification"] for x in measurements] != ["miss", "hit", "miss"]
                or not all(x["passed"] is True and all(x["checks"].values()) for x in measurements)
                or measurements[0]["cache_key"] != measurements[1]["cache_key"]
                or measurements[0]["cache_key"] == measurements[2]["cache_key"]
                or measurements[1]["checks"].get("output_not_replaced") is not True
                or not all(x["checks"].get("actual_program_output") is True for x in measurements)):
            raise ValueError("cache phase evidence differs")
    names = ["cold", "hit", "existing_export", "source_alias", "corrupt_output", "recovered_hit",
             "corrupt_record", "record_recovered", "missing_output", "context_change", "source_edit",
             "edited_hit", "disabled", "disabled_did_not_publish", "new_output", "backend_replaced"]
    if [x.get("stage") for x in r.get("controls", [])] != list(roles):
        raise ValueError("cache witness stages differ")
    for stage in r["controls"]:
        if ([x["id"] for x in stage["cases"]] != names
                or not all(x["passed"] is True and x["backend_invoked"] ==
                           (x["id"] not in ("hit", "existing_export", "source_alias", "recovered_hit",
                                            "record_recovered", "edited_hit")) for x in stage["cases"])):
            raise ValueError("cache witness inventory differs")
    for env in (r["source_free_before"], r["source_free_after"]):
        if env["stage0_source_tree_present"] or any(env["command_lookup"].values()):
            raise ValueError("cache qualification was not source-free")
    return {"cache_receipt_sha256": hashlib.sha256(raw).hexdigest(),
            "cache_builds": 24, "cache_controls": 32}


def check_data_cli(slug, output, archive, bootstrap_sha):
    scenarios = {"csv-check": (138, 137), "dep-index": (112, 107)}
    if slug not in scenarios:
        raise ValueError("unknown independent data CLI: " + slug)
    count = scenarios[slug][int(os.name == "nt")]
    native, sanitized = 3 * count, 2 * count if sys.platform == "linux" else 0
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    witness = archive.with_suffix(archive.suffix + ".verification.json").read_bytes()
    proof = json.loads(witness)
    metadata = archive.with_suffix(archive.suffix + ".json").read_bytes()
    package = json.loads(metadata)
    h = lambda data: hashlib.sha256(data).hexdigest()
    with archive.open("rb") as source:
        archive_sha = hashlib.file_digest(source, "sha256").hexdigest()
    if (report.get("schema") != "yavo-" + slug + "-acceptance/1"
            or report.get("status") != "passed" or report.get("formal") is not True
            or report.get("reference_mode") != "frozen-fixtures" or report.get("producer") != "stage2"
            or report.get("bootstrap_receipt_sha256") != bootstrap_sha
            or set(report.get("producers", {})) != {"stage1", "stage2"}
            or report.get("applicable_scenarios") != count
            or report.get("application_executions") != native or report.get("passed") != native
            or report.get("failed") != 0 or report.get("timing_build_attempts") != 6
            or report.get("sanitizer_application_executions") != sanitized
            or report.get("sanitizers", {}).get("status") != ("passed" if sanitized else "not_applicable")
            or proof.get("schema") != "yavo-independent-data-cli-verification/1" or proof.get("status") != "passed"
            or proof.get("application") != slug or proof.get("producer") != "stage2"
            or proof.get("bootstrap_receipt_sha256") != bootstrap_sha
            or proof.get("application_receipt_sha256") != h(raw)
            or proof.get("native_executions") != native or proof.get("sanitizer_executions") != sanitized
            or proof.get("cache_builds") != 6
            or package.get("member_prefix") != slug or package.get("sha256") != archive_sha
            or proof.get("package", {}).get("metadata_sha256") != h(metadata)
            or proof.get("package", {}).get("sha256") != archive_sha):
        raise ValueError("independent data CLI qualification does not match bootstrap, inventory and archive: " + slug)
    for env in (report["source_free_before"], report["source_free_after"]):
        if env["stage0_source_tree_present"] or any(env["command_lookup"].values()):
            raise ValueError("independent data CLI qualification was not source-free")
    return {"receipt_sha256": h(raw), "verification_sha256": h(witness), "archive_sha256": archive_sha,
            "native_executions": native, "sanitizer_executions": sanitized, "cache_builds": 6}


def check_sanitizer_evidence(slug, output, archive, bootstrap_sha):
    if sys.platform != "linux":
        raise ValueError("independent sanitizer evidence is Linux-only")
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    witness = archive.with_suffix(archive.suffix + ".verification.json").read_bytes()
    proof = json.loads(witness)
    metadata = archive.with_suffix(archive.suffix + ".json").read_bytes()
    package = json.loads(metadata)
    h = lambda data: hashlib.sha256(data).hexdigest()
    with archive.open("rb") as source:
        archive_sha = hashlib.file_digest(source, "sha256").hexdigest()
    if slug == "system-sanitize":
        valid = (report.get("schema") == "yavo-system-sanitizers/1"
                 and report.get("reference_mode") == "frozen-fixtures"
                 and report.get("bootstrap_receipt_sha256") == bootstrap_sha
                 and set(report.get("producers", {})) == {"stage1", "stage2"}
                 and report.get("interface_executions") == proof.get("interface_executions") == 14
                 and report.get("execution_count") == 15 and proof.get("runtime_executions") == 1
                 and proof.get("schema") == "yavo-system-sanitizers-verification/1")
        counts = {"interface_executions": 14, "runtime_executions": 1}
    elif slug == "selfhost-sanitizers":
        cases = json.loads((ROOT / "selfhost/tests/cases.json").read_bytes())["cases"]
        executable = sum(c["kind"] in ("run", "panic") for c in cases)
        inputs = report.get("inputs", {})
        compiler = report.get("compiler_sanitizers", {})
        valid = (report.get("schema") == "yavo-selfhost-sanitizer-validation/1"
                 and inputs.get("reference_mode") == "frozen-fixtures" and "stage0" not in inputs
                 and inputs.get("bootstrap_receipt", {}).get("sha256") == bootstrap_sha
                 and report.get("passed") == report.get("total") == proof.get("programs") == executable + 1
                 and report.get("failed") == report.get("not_run") == 0
                 and report.get("self_hosted") is True and compiler.get("status") == "passed"
                 and compiler.get("case_passed") == proof.get("compiler_checks") == len(cases)
                 and compiler.get("emission_passed") == proof.get("compiler_emissions") == executable
                 and compiler.get("stress_passed") == proof.get("stress") == 8
                 and compiler.get("json_diagnostics_passed") is True and proof.get("diagnostic_executions") == 186
                 and compiler.get("self_compilation_passed") is True and proof.get("fixed_point") is True
                 and proof.get("schema") == "yavo-selfhost-sanitizers-verification/1")
        counts = {"programs": executable + 1, "compiler_checks": len(cases),
                  "compiler_emissions": executable, "stress": 8, "diagnostic_executions": 186}
    else:
        raise ValueError("unknown sanitizer evidence: " + slug)
    if (not valid or report.get("formal") is not True or report.get("status") != "passed"
            or proof.get("status") != "passed" or proof.get("reference_mode") != "frozen-fixtures"
            or proof.get("bootstrap_receipt_sha256") != bootstrap_sha or proof.get("receipt_sha256") != h(raw)
            or proof.get("capability_controls") != 3 or package.get("member_prefix") != slug
            or package.get("sha256") != archive_sha or proof.get("package", {}).get("sha256") != archive_sha
            or proof.get("package", {}).get("metadata_sha256") != h(metadata)):
        raise ValueError("sanitizer qualification does not match bootstrap, inventory and archive: " + slug)
    for env in (report["source_free_before"], report["source_free_after"]):
        if env["stage0_source_tree_present"] or any(env["command_lookup"].values()):
            raise ValueError("sanitizer qualification was not source-free")
    return {"receipt_sha256": h(raw), "verification_sha256": h(witness), "archive_sha256": archive_sha,
            "capability_controls": 3, **counts}


def prepare():
    base = dict(os.environ)
    path_key = next(key for key in base if key.upper() == "PATH")
    entries = base[path_key].split(os.pathsep)
    if os.name == "nt":
        entries = [entry.strip('"') for entry in entries]
    base[path_key] = os.pathsep.join(entry for entry in entries if Path(entry).is_absolute())
    clean, removal = seed.rust_free_environment(base)
    # GITHUB_ENV is applied by the runner to *later* steps. 'before' checks that
    # those steps actually observe the scrubbed environment on this OS.
    inspect(ROOT, clean)
    with Path(base["GITHUB_ENV"]).open("a", encoding="utf-8", newline="\n") as out:
        out.write("PATH=" + clean[path_key] + "\n")
        for key in base.keys() - clean.keys():
            out.write(key + "=\n")
    print(json.dumps({"removed_path_entries": removal["removed_path_entries"]}))


RETIREMENT_EVIDENCE = {
    "spec-retirement": ("yavo-spec-retirement-verification/1", "receipt_sha256"),
    "semantic-retirement": ("yavo-semantic-retirement-verification/1", "receipt_sha256"),
    "selfhost-modulelinks": ("yavo-module-links-verification/1", "receipt_sha256"),
    "runtime-retirement": ("yavo-runtime-retirement-verification/1", "runtime_receipt_sha256"),
    "target-retirement": ("yavo-target-retirement-verification/1", "receipt_sha256"),
    "execution-retirement": ("yavo-execution-retirement-verification/1", "receipt_sha256"),
    "filesystem-retirement": ("yavo-filesystem-retirement-verification/1", "receipt_sha256"),
    "p0-native": ("yavo-p0-native-allocation-verification/1", "p0_native_receipt_sha256"),
}

RETIREMENT_PRODUCERS = {
    "spec-retirement": "yavo-spec-retirement/1",
    "semantic-retirement": "yavo-semantic-retirement/1",
    "selfhost-modulelinks": "yavo-module-links-acceptance/1",
    "runtime-retirement": "yavo-runtime-retirement/1",
    "target-retirement": "yavo-target-retirement-acceptance/1",
    "execution-retirement": "yavo-execution-retirement/1",
    "filesystem-retirement": "yavo-filesystem-retirement/1",
    "p0-native": "yavo-p0-native-allocation/1",
}


def check_retirement_evidence(slug, output, archive, bootstrap_sha):
    schema, receipt_field = RETIREMENT_EVIDENCE[slug]
    formal_field = "formal_acceptance" if slug in ("target-retirement", "selfhost-modulelinks") else "formal"
    raw = (output / "receipt.json").read_bytes()
    producer = json.loads(raw)
    witness_raw = archive.with_suffix(archive.suffix + ".verification.json").read_bytes()
    proof = json.loads(witness_raw)
    metadata_raw = archive.with_suffix(archive.suffix + ".json").read_bytes()
    metadata = json.loads(metadata_raw)
    h = lambda data: hashlib.sha256(data).hexdigest()
    with archive.open("rb") as file:
        archive_hash = hashlib.file_digest(file, "sha256").hexdigest()
    if (producer.get("schema") != RETIREMENT_PRODUCERS[slug]
            or producer.get("status") != "passed" or producer.get(formal_field) is not True
            or any(producer[field] is not True for field in ("formal", "formal_acceptance") if field in producer)
            or producer.get("reference_mode") != "frozen-fixtures"
            or producer.get("bootstrap", {}).get("receipt_sha256") != bootstrap_sha
            or proof.get("schema") != schema or proof.get("status") != "passed"
            or proof.get("formal") is not True or proof.get("reference_mode") != "frozen-fixtures"
            or proof.get("bootstrap_receipt_sha256") != bootstrap_sha
            or proof.get(receipt_field) != h(raw)
            or proof.get("package", {}).get("sha256") != archive_hash
            or proof.get("package", {}).get("metadata_sha256") != h(metadata_raw)
            or metadata.get("sha256") != archive_hash or metadata.get("member_prefix") != slug):
        raise ValueError("retired product contract is not bound to the completed Full bootstrap: " + slug)
    for state in (producer["source_free_before"], producer["source_free_after"]):
        if state["stage0_source_tree_present"] or any(state["command_lookup"].values()):
            raise ValueError("retired product contract was not source-free: " + slug)
    return {"receipt_sha256": h(raw), "verification_sha256": h(witness_raw), "archive_sha256": archive_hash,
            "bootstrap_receipt_sha256": bootstrap_sha, "verification_schema": schema}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "before", "after"))
    parser.add_argument("--require-no-stage0-source", action="store_true")
    parser.add_argument("--tier", choices=("core", "full-fixtures"), default="core",
                        help="expected bootstrap tier for the after check")
    parser.add_argument("--application-output", type=Path, help="attest the verified frozen applications")
    parser.add_argument("--test-summary-output", type=Path, help="attest the independent test-summary CLI receipt")
    parser.add_argument("--test-summary-archive", type=Path, help="attest the verified portable evidence archive")
    parser.add_argument("--digest-output", type=Path, help="attest the verified source hashing receipt")
    parser.add_argument("--errors-output", type=Path, help="attest verified standard-error receipt")
    parser.add_argument("--errors-archive", type=Path, help="attest verified standard-error archive")
    parser.add_argument("--cache-output", type=Path, help="attest the same-output cache receipt")
    parser.add_argument("--data-cli", nargs=3, action="append", default=[], metavar=("APP", "OUTPUT", "ARCHIVE"),
                        help="attest a verified independent data CLI receipt and package")
    parser.add_argument("--sanitizer-evidence", nargs=3, action="append", default=[], metavar=("GATE", "OUTPUT", "ARCHIVE"),
                        help="attest verified independent Linux sanitizer receipts and archives")
    parser.add_argument("--retirement-evidence", nargs=3, action="append", default=[], metavar=("GATE", "OUTPUT", "ARCHIVE"),
                        help="bind all eight migrated semantic, runtime, process, filesystem, target and native P0 contracts")
    args = parser.parse_args()
    if (args.cache_output or args.application_output or args.test_summary_output or args.test_summary_archive or args.digest_output
            or args.errors_output or args.errors_archive or args.data_cli or args.sanitizer_evidence or args.retirement_evidence) and (
            args.phase != "after" or args.tier != "full-fixtures"):
        parser.error("application evidence requires after --tier full-fixtures")
    if bool(args.test_summary_output) != bool(args.test_summary_archive):
        parser.error("test-summary receipt and archive must be supplied together")
    if bool(args.errors_output) != bool(args.errors_archive):
        parser.error("standard-error receipt and archive must be supplied together")
    if args.data_cli and sorted(row[0] for row in args.data_cli) != ["csv-check", "dep-index"]:
        parser.error("independent data CLI qualification requires exactly one CSV and one dependency-index archive")
    if args.sanitizer_evidence and (sys.platform != "linux" or
            sorted(row[0] for row in args.sanitizer_evidence) != ["selfhost-sanitizers", "system-sanitize"]):
        parser.error("Linux sanitizer qualification requires exactly one system and one selfhost archive")
    if args.retirement_evidence and sorted(row[0] for row in args.retirement_evidence) != sorted(RETIREMENT_EVIDENCE):
        parser.error("retirement qualification requires exactly one of each of the eight migrated gates")
    if args.phase == "prepare":
        prepare()
        return
    expected = os.environ.get("YAVO_CI_MACHINE")
    if expected and platform.machine() != expected:
        raise ValueError("runner architecture differs from the named Core matrix entry")
    evidence = inspect(ROOT, os.environ, require_source_free=args.require_no_stage0_source)
    ci = ROOT / "compiler/target/ci"
    if args.phase == "after":
        evidence.update(check_receipt(ci / "selfhost/receipt.json", args.tier))
        if args.digest_output:
            evidence.update(check_digest(args.digest_output, evidence["receipt_sha256"]))
        if args.errors_output:
            evidence.update(check_errors(args.errors_output, args.errors_archive, evidence["receipt_sha256"]))
        if args.cache_output:
            evidence.update(check_cache(args.cache_output, evidence["receipt_sha256"]))
        if args.application_output:
            evidence.update(check_applications(args.application_output, evidence["receipt_sha256"]))
        if args.test_summary_output:
            evidence.update(check_test_summary(args.test_summary_output, args.test_summary_archive,
                                               evidence["receipt_sha256"]))
        if args.data_cli:
            evidence["independent_data_cli"] = {slug: check_data_cli(slug, Path(output), Path(archive), evidence["receipt_sha256"])
                                                for slug, output, archive in args.data_cli}
        if args.sanitizer_evidence:
            evidence["independent_sanitizers"] = {slug: check_sanitizer_evidence(slug, Path(output), Path(archive), evidence["receipt_sha256"])
                                                  for slug, output, archive in args.sanitizer_evidence}
        if args.retirement_evidence:
            evidence["retired_product_contracts"] = {slug: check_retirement_evidence(slug, Path(output), Path(archive), evidence["receipt_sha256"])
                                                     for slug, output, archive in args.retirement_evidence}
    evidence.update(phase=args.phase, host=platform.machine(), platform=sys.platform)
    ci.mkdir(parents=True, exist_ok=True)
    (ci / ("core-environment-" + args.phase + ".json")).write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence))


if __name__ == "__main__":
    main()

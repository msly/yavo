"""Public Full bootstrap: complete frozen semantics and seven applications."""
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/ci"))
sys.path.insert(0, str(ROOT / "tools/seed"))
import core_environment
import csv_support as support
import seed


def commands(options):
    output = options.output.resolve()
    application = output / "applications"
    first = [sys.executable, ROOT / "selfhost/bootstrap.py", "--tier", "full-fixtures", "--output", output]
    if options.zig is not None:
        first += ["--zig", options.zig.resolve()]
    return [
        ("semantics", first),
        ("semantic-replay", [sys.executable, ROOT / "tools/ci/full_fixture_receipt.py", "--bootstrap-output", output]),
        ("applications", [sys.executable, ROOT / "tools/ci/full_applications.py", "--bootstrap-output", output, "--output", application]),
        ("application-replay", [sys.executable, ROOT / "tools/ci/full_application_receipt.py", "--bootstrap-output", output, "--application-output", application]),
    ]


def run_product_full(options):
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="full-attempt-", dir=output))
    report_path = output / "full-receipt.json"
    report = {"schema": "yavo-product-full-bootstrap/1", "status": "running",
              "reference_mode": "frozen-fixtures", "scope": "complete semantic bootstrap and seven frozen applications",
              "work": str(work),
              "steps": [], "broader_ci": ".github/workflows/ci.yml adds native CLI, concurrency, targets, independent sanitizers and archive verification"}
    support.save(report_path, report)
    try:
        environment, scrub = seed.rust_free_environment()
        report["environment_scrub"] = scrub
        report["source_free_before"] = core_environment.inspect(ROOT, environment, require_source_free=True)
        for label, argv in commands(options):
            print("Full bootstrap: " + label, flush=True)
            record, _out, _err = support.execute(argv, work / "commands" / label, ROOT, environment, {}, 10800)
            report["steps"].append({"id": label, "command": record})
            support.save(report_path, report)
            if record["exit_code"] != 0 or record["timed_out"]:
                raise ValueError("product Full step failed: " + label)
        report["source_free_after"] = core_environment.inspect(ROOT, environment, require_source_free=True)
        report["bootstrap"] = core_environment.check_receipt(output / "receipt.json", "full-fixtures")
        report["applications"] = core_environment.check_applications(output / "applications", report["bootstrap"]["receipt_sha256"])
        report["status"] = "passed"
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        report.update(status="failed", error=str(error))
    support.save(report_path, report)
    print(json.dumps({key: report[key] for key in ("status", "error") if key in report}), flush=True)
    return 0 if report["status"] == "passed" else 1

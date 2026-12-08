#!/usr/bin/env python3
"""Run the seven bootstrap applications with the qualified frozen-fixture compilers."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

import selfhost_driver as driver
from full_fixture_receipt import bootstrap

ROOT = driver.ROOT
DEFAULT_OUTPUT = ROOT / "compiler/target/ci/full-applications"
APPLICATIONS = {
    "test-summary": ("application", "stage1"),
    "unit-conversion": ("conversion_application", "stage2"),
    "text-diff": ("diff_application", "stage2"),
    "sliding-median": ("median_application", "stage2"),
    "atomic-ledger": ("ledger_application", "stage2"),
    "csv-check": ("csv_application", "stage2"),
    "dep-index": ("dep_application", "stage2"),
}


def application_inputs():
    files = {}
    for module, _stage in APPLICATIONS.values():
        files.update(bootstrap.application_module(module).inputs())
    for path in (Path(__file__), ROOT / "selfhost/frozen_application.py", ROOT / "tools/ci/windows_support.py",
                 ROOT / "tools/ci/csv_support.py", ROOT / "tools/ci/selfhost_driver.py",
                 ROOT / "tools/ci/full_fixture_receipt.py", ROOT / "tools/ci/full_application_receipt.py"):
        files[str(path.resolve())] = driver.digest(path)
    return files


def qualify(bootstrap_output, output):
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "receipt.json"
    work = Path(tempfile.mkdtemp(prefix="run-", dir=output))
    report = {"schema": "yavo-frozen-applications/1", "reference_mode": "frozen-fixtures",
              "work": str(work), "status": "running", "applications": {}}
    # Publish a running receipt before checking inputs so a failed retry cannot leave a previous pass.
    driver.save(report_path, report)
    try:
        bound = {}
        compilers, qualification = driver.bootstrap_drivers(bootstrap_output, bound)
        if "full_fixtures" not in qualification:
            raise ValueError("the seven applications require the complete frozen semantic inventory")
        producers = dict(compilers)
        zig = Path(qualification["zig"]["path"])
        report.update(bootstrap_receipt_sha256=qualification["receipt_sha256"],
                      producers={k: {"path": str(p), "sha256": bound[str(p)]} for k, p in compilers},
                      zig={"path": str(zig), "sha256": bound[str(zig)]}, inputs=application_inputs())
        environment = dict(os.environ, YAVO_ALLOC_CHECK="1", YAVO_NO_CACHE="1")
        frontend_environment = dict(environment, PATH="")
        for slug, (module, stage) in APPLICATIONS.items():
            directory = work / slug
            result = bootstrap.application_module(module).check(
                producers[stage], None, zig, directory, environment, frontend_environment,
                bootstrap.CC_FLAGS, bootstrap.EXE)
            path = directory / "result.json"
            driver.save(path, result)
            report["applications"][slug] = {"producer": stage, "result_sha256": driver.digest(path)}
            driver.save(report_path, report)
            if result.get("passed") is not True:
                raise ValueError(f"{slug} failed: {result.get('error', path)}")
            print(f"{slug}: passed ({stage})", flush=True)
        if application_inputs() != report["inputs"] or any(driver.digest(p) != sha for p, sha in bound.items()):
            raise ValueError("application or bootstrap inputs changed during qualification")
        report["status"] = "passed"
    except (KeyError, OSError, ValueError, RuntimeError, TypeError) as error:
        report.update(status="failed", error=str(error))
    driver.save(report_path, report)
    print(json.dumps({k: report[k] for k in ("status", "error") if k in report}))
    return 0 if report["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    source, dest = args.bootstrap_output.resolve(), args.output.resolve()
    if (source / "receipt.json" if source.is_dir() else source) == dest / "receipt.json":
        parser.error("bootstrap and application receipts need distinct output paths")
    return qualify(source, dest)


if __name__ == "__main__":
    sys.exit(main())

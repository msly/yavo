#!/usr/bin/env python3
"""Reproduce the language-boundary baseline; not a stable-language CI contract."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
# Future proposals are deliberately rejection observations, not permanent requirements.
CASES = (
    ("builtin_borrow_capture", None, "1\n"),
    ("explicit_iteration", None, "1\n0\n"),
    ("predicate_policy", None, "5\n2\n-1\n"),
    ("proposed_function_parameter", "E0020", None),
    ("untyped_lambda_value", "U0001", None),
    ("custom_for", "E0001", None),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--examples", action="store_true", help="also run both independent example suites")
    options = parser.parse_args()
    compiler = options.compiler.resolve(strict=True)
    version = subprocess.check_output([str(compiler), "--version"], text=True, timeout=15).strip()
    result = {"compiler_sha256": hashlib.sha256(compiler.read_bytes()).hexdigest(),
              "version": version, "cases": []}
    with tempfile.TemporaryDirectory(prefix="yavo-abstract-baseline-") as directory:
        for label, reject, expected in CASES:
            source = ROOT / "probes" / (label + ".yv")
            checked = subprocess.run([str(compiler), "check", str(source), "--json"],
                                     capture_output=True, cwd=directory, timeout=30)
            diagnostics = json.loads(checked.stdout)
            observed = [item["code"] for item in diagnostics["diagnostics"] if item["severity"] == "ERROR"]
            ok = (checked.returncode == (1 if reject else 0) and not checked.stderr
                  and observed == ([reject] if reject else [])
                  and diagnostics["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest())
            row = {"name": label, "expected_diagnostic": reject, "diagnostics": observed,
                   "source_sha256": diagnostics["source_sha256"], "stdout": None}
            if expected is not None and ok:
                ran = subprocess.run([str(compiler), "run", str(source)], capture_output=True,
                                     cwd=directory, text=True, timeout=120)
                row["stdout"] = ran.stdout
                ok = ran.returncode == 0 and not ran.stderr and ran.stdout == expected
            if label == "predicate_policy" and ok:
                report = subprocess.run([str(compiler), "allocations", "concreteChecks", "--file",
                                         str(source), "--json"], cwd=directory, capture_output=True, timeout=30)
                summary = json.loads(report.stdout)
                row["allocator"] = {"subject": summary["subject"], "status": summary["status"],
                                    "has_unknown": summary["has_unknown"]}
                ok = (report.returncode == 0 and not report.stderr and summary["status"] == "no_alloc"
                      and summary["has_unknown"] is False and summary["source_sha256"] == row["source_sha256"])
            row["passed"] = ok
            result["cases"].append(row)
    result["example_suites"] = []
    if options.examples:
        repository = ROOT.parents[1]
        env = dict(os.environ, YAVO=str(compiler), YAVO_ALLOC_CHECK="1")
        for name, args in (("lazy-lines", ["examples/lazy-lines/test.py", "-v"]),
                           ("interface-copy", ["examples/interface-copy/check.py", "--compiler", str(compiler)])):
            test = subprocess.run([sys.executable, "-B", *args], cwd=repository, env=env,
                                  capture_output=True, text=True, timeout=180)
            result["example_suites"].append({"name": name, "passed": test.returncode == 0,
                                              "stdout": test.stdout, "stderr": test.stderr})
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if all(row["passed"] for row in result["cases"] + result["example_suites"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())

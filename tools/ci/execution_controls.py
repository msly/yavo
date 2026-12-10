#!/usr/bin/env python3
"""Retain native executor unittest failures without using the executor under test."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/execution-controls")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=args.output.resolve()))
    argv = [sys.executable, str(ROOT / "tools/ci/execution_retirement_test.py"), "-v"]
    report = {"schema": "yavo-execution-controls/1", "argv": argv, "cwd": str(ROOT),
              "platform": sys.platform, "commit": os.environ.get("GITHUB_SHA"),
              "started_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    try:
        result = subprocess.run(argv, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
        code, out, err, timed_out = result.returncode, result.stdout, result.stderr, False
    except subprocess.TimeoutExpired as error:
        code, out, err, timed_out = 124, error.stdout or b"", error.stderr or b"", True
    for name, data in (("stdout", out), ("stderr", err)):
        path = work / (name + ".bin")
        path.write_bytes(data)
        report[name] = {"path": str(path), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    report.update(exit_code=code, timed_out=timed_out, status="passed" if code == 0 else "failed",
                  completed_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    (work / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    sys.stdout.buffer.write(out)
    sys.stderr.buffer.write(err)
    print(json.dumps({"status": report["status"], "receipt": str(work / "receipt.json")}), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

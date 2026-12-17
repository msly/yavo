#!/usr/bin/env python3
"""The negative fixture is not a native runtime test."""
import argparse
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
FIXTURE = "reject_active_utf8_view.yv"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yavo", type=Path, help="absolute compiler path")
    args = parser.parse_args()
    result = subprocess.run(
        [args.yavo.resolve(strict=True), "check", "--json", FIXTURE],
        cwd=HERE, capture_output=True, timeout=30,
    )
    try:
        payload = json.loads(result.stdout)
        errors = [d for d in payload["diagnostics"] if d["severity"] == "ERROR"]
        ok = (result.returncode == 1 and not result.stderr
              and payload["schema"] == "yavo-diagnostics/p0"
              and payload["error_count"] == 1 and len(errors) == 1
              and [errors[0][k] for k in ("code", "file", "line", "column")]
                  == ["E0102", FIXTURE, 4, 32])
    except (ValueError, TypeError, KeyError):
        ok = False
    if not ok:
        raise SystemExit(
            f"expected E0102 at {FIXTURE}:4:32, exit 1; got {result.returncode}\n"
            f"stdout: {result.stdout!r}\nstderr: {result.stderr!r}"
        )
    print(result.stdout.decode("utf-8").rstrip())


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check exact primary ownership/type errors; a second unrelated failure is not a pass."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
CASES = {
    "reject_forge.yv": ("E0010", 2, 28),
    "reject_mix.yv": ("E0001", 2, 45),
    "reject_moved.yv": ("E0402", 5, 22),
    "reject_borrow.yv": ("E0102", 4, 29),
    "reject_thread_close.yv": ("E0102", 6, 33),
    "reject_read_into_view.yv": ("E0102", 4, 33),
    "reject_read_into_alias.yv": ("E0102", 7, 49),
    "reject_endpoint_moved.yv": ("E0402", 5, 31),
    "reject_endpoint_borrow.yv": ("E0102", 4, 29),
    "reject_endpoint_listener.yv": ("E0001", 2, 49),
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("yavo", type=Path)
    yavo = p.parse_args().yavo.resolve(strict=True)
    result = []
    for name, expected in CASES.items():
        run = subprocess.run([yavo, "check", "--json", name], cwd=HERE,
                             capture_output=True, timeout=30)
        doc = json.loads(run.stdout)
        errors = [d for d in doc["diagnostics"] if d["severity"] == "ERROR"]
        actual = [(d["code"], d["line"], d["column"]) for d in errors]
        if (run.returncode != 1 or run.stderr or actual != [expected]
                or errors[0]["file"] != name or doc["error_count"] != 1
                or doc["source_sha256"] != hashlib.sha256((HERE / name).read_bytes()).hexdigest()):
            raise SystemExit(f"{name}: got exit {run.returncode}, {actual}, stderr={run.stderr!r}")
        result.append({"case": name, "code": expected[0], "line": expected[1], "column": expected[2]})
    print(json.dumps(result))


if __name__ == "__main__":
    main()

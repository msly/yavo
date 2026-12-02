#!/usr/bin/env python3
"""Differential check between two Yavo compilers over the original corpus.

For every program in selfhost/tests/original-corpus.json (and any extra --path), run
`emit-c` with the old and the new compiler from the repository root and require the same exit
code, stdout, stderr and generated C. Use it for refactors and optimizations, which must not
change behavior, and to compare a candidate against the seed-built compiler.
A feature batch may accept programs the old compiler rejected (`newly_accepted`) or reject them
with a better diagnostic (`changed_rejections`); both are listed for review and neither fails
the check. A program the old compiler accepted must come out byte for byte the same
(`regressions`, which fail the check).
Python's standard library only.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "selfhost" / "tests" / "original-corpus.json"


def run(compiler: Path, source: str, workdir: Path, label: str):
    output = workdir / (label + ".c")
    started = time.monotonic()
    try:
        process = subprocess.run([str(compiler), "emit-c", source, "-o", str(output)], cwd=ROOT,
                                 stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        code, out, err = process.returncode, process.stdout, process.stderr
    except subprocess.TimeoutExpired:
        code, out, err = 124, b"", b"timeout"
    seconds = time.monotonic() - started
    data = output.read_bytes() if output.is_file() else None
    return {"code": code, "stdout": out, "stderr": err, "c": data}, seconds


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--old", type=Path, required=True)
    parser.add_argument("--new", type=Path, required=True)
    parser.add_argument("--path", action="append", default=[], help="extra program, relative to the repository root")
    parser.add_argument("--limit", type=int, default=0, help="only the first N programs")
    parser.add_argument("--verbose", action="store_true", help="list every difference, not the first 20")
    args = parser.parse_args()
    files = [item["path"] for item in json.loads(CORPUS.read_text(encoding="utf-8"))["files"]]
    files += args.path
    if args.limit:
        files = files[:args.limit]
    regressions, newly_accepted, changed_rejections = [], [], []
    accepted, total = 0, {"old": 0.0, "new": 0.0}
    with tempfile.TemporaryDirectory(prefix="yavo-diff-") as tmp:
        for index, source in enumerate(files):
            work = Path(tmp) / str(index)
            work.mkdir()
            old, old_seconds = run(args.old.resolve(), source, work, "old")
            new, new_seconds = run(args.new.resolve(), source, work, "new")
            total["old"] += old_seconds
            total["new"] += new_seconds
            if old["code"] == 0:
                accepted += 1
            if old == new:
                continue
            if old["code"] == 0:
                regressions.append(source)
            elif new["code"] == 0:
                newly_accepted.append(source)
            else:
                changed_rejections.append(source)
    shown = None if args.verbose else 20
    print(json.dumps({"programs": len(files), "accepted_by_old": accepted,
                      "regressions": regressions[:shown], "regression_count": len(regressions),
                      "changed_rejections": changed_rejections[:shown],
                      "changed_rejection_count": len(changed_rejections),
                      "newly_accepted": newly_accepted[:shown], "newly_accepted_count": len(newly_accepted),
                      "seconds": {key: round(value, 2) for key, value in total.items()}}, indent=2))
    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())

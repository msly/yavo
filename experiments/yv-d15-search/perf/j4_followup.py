"""Independent j4 follow-up; never pool with or replace the first eight pairs."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import run as d15


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("old", "new", "scratch"):
        ap.add_argument("--" + name, type=Path, required=True)
    ap.add_argument("--cpus", nargs="+", type=int, required=True)
    args = ap.parse_args()
    args.controls = False
    d15.require(not os.getenv("LD_PRELOAD"), "remove external interposition first")
    d15.require(len(set(args.cpus)) >= 4 and set(args.cpus) <= os.sched_getaffinity(0), "choose at least 4 CPUs")
    d15.SHAPES = ("tree", "large.log")
    d15.VARIANTS = [("rows", 4), ("count", 4)]
    d15.PAIRS = 16
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(), prefix="yv-d15-j4-") as tmp:
        result = d15.run(args, Path(tmp))
        result.update(followup=d15.digest(Path(__file__)), serial_cpu=None)
        print(json.dumps(result, indent=2))

"""Replay the low-inode D15 stable/blocked/offset oracles for D23."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve().parent
D15 = HERE.parent / "yv-d15-search" / "verify" / "search.py"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for p in ("baseline", "candidate", "probe", "scratch"):
        ap.add_argument(p, type=Path)
    a = ap.parse_args()
    d15 = runpy.run_path(str(D15))
    bins = {k: getattr(a,k).resolve(strict=True) for k in ("baseline","candidate","probe")}
    with tempfile.TemporaryDirectory(dir=a.scratch.resolve(strict=True), prefix="d23-search-") as t:
        root = Path(t)
        offsets = d15["offsets"](bins["probe"], root)
        stable = {}
        interrupted = {}
        for k in ("baseline","candidate"):
            wd=root/k
            wd.mkdir()
            stable[k]=d15["stable"](bins[k],wd)
            # Both baseline (D15+) and D23 use an open handle, never reopen.
            interrupted[k]=d15["blocked"](bins[k],wd,True)
        assert stable["baseline"]==stable["candidate"]
        assert {k:v["result"] for k,v in interrupted["baseline"].items()}=={
                  k:v["result"] for k,v in interrupted["candidate"].items()}
    print(json.dumps(dict(offset_samples=len(offsets),offset_invocations=len(offsets)*2,
                          per_arm_stable_invocations=len(stable["baseline"])*len(d15["JOBS"])*2,
                          per_arm_blocked=len(interrupted["baseline"]),
                          bins={k:sha(v) for k,v in bins.items()},d15_oracle_sha256=sha(D15),
                          offsets=offsets,stable=stable,interrupted=interrupted),indent=2))


if __name__=="__main__":
    main()

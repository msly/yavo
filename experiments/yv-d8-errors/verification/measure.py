"""Run only after qualification, builds and other performance work are idle."""
import argparse
import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics as st
import subprocess
import time

from gate import APPS, SOURCE, digest, expect

PAIRS = 24
ARMS = ("before", "after")
SAMPLES = 8192
DATA = b'{"x":123,"s":"abc,def","extra":[1,{"a":true}]}\r\n' * SAMPLES
CSV = b's,x\n' + b'"abc,def",123\n' * SAMPLES
GREETING = '你好，"Yavo" 👋\n'.encode()


def sample(cmd, cwd, n, data=b"", want=b""):
    elapsed = []
    for _ in range(n):
        start = time.perf_counter_ns()
        p = subprocess.run(cmd, cwd=cwd, input=data, capture_output=True, timeout=15)
        elapsed.append(time.perf_counter_ns() - start)
        if (p.returncode, p.stdout, p.stderr) != (0, want, b""):
            raise AssertionError((cmd, p.returncode, p.stdout[:128], p.stderr[:128]))
    return elapsed


def pairs(cases):
    for i in (0, 1):
        sample(*cases[i])  # Discard exactly one full group per arm.
    rows = []
    for i in range(PAIRS):
        order = ARMS[::(-1 if i % 2 else 1)]
        row = {"order": list(order)}
        for arm in order:
            row[arm] = sample(*cases[ARMS.index(arm)])
        rows.append(row)
    result = {"raw_ns": rows}
    for arm in ARMS:
        ms = [st.median(row[arm]) / 1e6 for row in rows]
        q1, _, q3 = st.quantiles(ms, method="inclusive")
        result[arm] = {"median_ms": st.median(ms), "q1_ms": q1, "q3_ms": q3}
    result["paired_median_pct"] = st.median(
        100 * (st.median(row["after"]) / st.median(row["before"]) - 1) for row in rows)
    result["after_faster_pairs"] = sum(st.median(r["after"]) < st.median(r["before"])
                                       for r in rows)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("before", "after", "compiler", "binaries"):
        p.add_argument("--" + k, type=lambda f: Path(f).resolve(strict=True), required=True)
    p.add_argument("--new-compiler", type=lambda f: Path(f).resolve(strict=True))
    args = p.parse_args()
    runs = {}
    meta = dict(start=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                affinity=sorted(os.sched_getaffinity(0)), load_start=os.getloadavg(),
                pairs=PAIRS, input_sha256=sha256(DATA).hexdigest(), input_bytes=len(DATA),
                rows=SAMPLES, compiler=digest(args.compiler), apps={})
    if args.new_compiler:
        meta["new_compiler"] = digest(args.new_compiler)
    roots = (args.before, args.after)
    for i, app in enumerate(APPS):
        src = Path("examples") / app / "main.yv"
        expect(digest(args.before / src), SOURCE[i], app)
        binaries = [args.binaries / (arm + "-" + ("loop" if i else "ndjson")) for arm in ARMS]
        meta["apps"][app] = {
            arm: dict(source=digest(root / src), executable=digest(binary),
                      executable_bytes=binary.stat().st_size)
            for arm, root, binary in zip(ARMS, roots, binaries)}
        # Same compiler and input path on each side. No Zig or build step here.
        runs[app + "/source-check"] = pairs([([args.compiler, "check", src], root, 5)
                                             for root in roots])
        if args.new_compiler:
            # Compiler-only comparison, hold the migrated source constant.
            runs[app + "/compiler-check"] = pairs([([cc, "check", src], args.after, 5)
                                                   for cc in (args.compiler, args.new_compiler)])
        if i:
            runs[app + "/run"] = pairs([([binary], root, 5, b"", GREETING)
                                        for root, binary in zip(roots, binaries)])
        else:
            runs[app + "/run"] = pairs([([binary, "--fields", "s,x", "-"], root, 1, DATA, CSV)
                                        for root, binary in zip(roots, binaries)])
    meta["load_end"] = os.getloadavg()
    meta["end"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    print(json.dumps(dict(meta=meta, runs=runs), separators=(",", ":")))


if __name__ == "__main__":
    main()

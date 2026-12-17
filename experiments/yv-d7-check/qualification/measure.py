"""Paired, no-cache, fresh-process wall timings. Run only after verify.py."""
import argparse
from itertools import permutations
import json
import os
from pathlib import Path
from statistics import median
import subprocess
from time import perf_counter_ns

from verify import D6, GOLDEN, CLI, TARGETS, digest, entry, source_hashes


def stats(data):
    m = median(data)
    return dict(median_us=round(m, 3), mad_us=round(median(abs(t-m) for t in data), 3),
                min_us=min(data), max_us=max(data), block_means_us=data)


def paired(new, old):
    ratios = [n / b for n, b in zip(new, old)]
    return dict(median_ratio=round(median(ratios), 6), wins=sum(r < 1 for r in ratios),
                pairs=len(ratios))


def batch(exe, root, app, n):
    argv = [exe, "check", entry(app)]
    start = perf_counter_ns()
    for _ in range(n):
        status = subprocess.run(argv, cwd=root, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if status:
            raise SystemExit(f"{app} check unexpectedly returned {status}")
    return round((perf_counter_ns() - start) / (1000 * n), 3)


def measure(base, candidate, old, source, app):
    cli = app in CLI
    commands = {"base": (base, source), "new": (candidate, source)}
    if cli:
        commands["anchor"] = (base, old)
    orders = list(permutations(commands)) * (4 if cli else 6)
    n = 7 if cli else (5 if app == "loopback-json" else 1)
    for exe, root in commands.values():
        batch(exe, root, app, min(3, n))
    raw = {k: [] for k in commands}
    for order in orders:
        for k in order:
            raw[k].append(batch(*commands[k], app, n))
    p = paired(raw["new"], raw["base"])
    report = dict(launches_per_block=n, orders=orders, timings={k: stats(v) for k, v in raw.items()},
                  new_vs_base=p)
    if cli:
        report["new_vs_anchor"] = paired(raw["new"], raw["anchor"])
        report["base_vs_anchor"] = paired(raw["base"], raw["anchor"])
        report["timing_gate"] = p["median_ratio"] <= .97 and p["wins"] >= 17
    else:
        report["timing_gate"] = p["median_ratio"] <= 1.03
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "candidate", "d5", "d6"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--cpu", type=int, default=2)
    opts = parser.parse_args()
    os.sched_setaffinity(0, {opts.cpu})
    os.environ["YAVO_NO_CACHE"] = "1"
    base, candidate, old, source = [v.resolve(strict=True) for v in
                                    (opts.base, opts.candidate, opts.d5, opts.d6)]
    gold = json.loads(GOLDEN.read_text())
    if digest(base.read_bytes()) != D6 or source_hashes(source) != gold["files"]:
        raise SystemExit("D6 compiler/source drift")
    if any(digest((old / entry(app)).read_bytes()) != gold["anchor"][app] for app in CLI):
        raise SystemExit("D5 anchor drift")
    result = dict(cpu=opts.cpu, load_before=os.getloadavg(), reference_sha256=D6,
                  compiler_sha256=digest(candidate.read_bytes()), frozen_sha256=digest(GOLDEN.read_bytes()))
    result["workloads"] = {app: measure(base, candidate, old, source, app) for app in TARGETS}
    result["load_after"] = os.getloadavg()
    result["timing_gate"] = all(w["timing_gate"] for w in result["workloads"].values())
    if source_hashes(source) != gold["files"]:
        raise RuntimeError("input changed during measurement")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

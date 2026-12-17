"""Recompute the decisions and displayed tables from the stored receipts only."""
import json
from pathlib import Path
from statistics import median
import sys

from compare import HERE, d3, decision, digest, order, require, summarize


def load(path):
    return json.loads(path.read_bytes())


def review(folder):
    build = load(folder / "prepare.json")
    check, bench, profile = [load(folder / f"{name}.json") for name in ("check", "bench", "profile")]
    for report in (check, bench, profile):
        require(report["preparation"] == digest(folder / "prepare.json"), "incorrect provenance")
        require(report["bindings"] == check["bindings"], "harness drift")
        require(report["allowed_cpus"] == check["allowed_cpus"] and report["cpu"] == check["cpu"],
                "host mismatch")
    for path, sha in check["bindings"].items():
        require(digest(d3.ROOT / path) == sha, f"changed input: {path}")
    require(set(check["passed"]) == {"old", "new", "original"}, "missing preflight")
    for arm in check["passed"].values():
        require(len(set(arm["d3"])) == 117 and len(set(arm["d4"])) == 40, "missing checks")
    require(bench["finished_ns"] < profile["started_ns"], "timing and profiling mixed")
    require(bench["decision"] == decision(bench["workloads"]), "decision drift")
    specs = load(d3.GOLDEN)["workloads"]
    require(set(specs) == set(bench["workloads"]) == set(profile["workloads"]), "missing shape")
    print(folder.name, build["sources"]["new"]["commit"], "promote:", bench["decision"]["promote"])
    print("shape jobs build median_ms MAD min max RSS_KiB_median_min_max switches")
    for shape, spec in specs.items():
        data = bench["workloads"][shape]
        for group, n in (("warmup", 2), ("measured", 8)):
            require(len(data[group]) == n, "missing block")
            for i, block in enumerate(data[group]):
                require([(r["build"], r["jobs"]) for r in block] == order(i, True), "bad order")
                for r in block:
                    require(r["stdout"] == spec["rows"]["stdout"] and r["exit"] == 0, "bad output")
        summary = summarize(data["measured"])
        require(summary == data["summary"], "summary drift")
        for jobs, pair in summary.items():
            for arm in ("old", "new", "original"):
                m, rss = pair[arm]["ms"], pair[arm]["rss_kib"]
                print(shape, jobs, arm, *(f"{m[k]:.2f}" for k in ("median", "mad", "min", "max")),
                      *(rss[k] for k in ("median", "min", "max")),
                      pair[arm]["voluntary_switches"]["median"])
            print("wins", pair["wins"], "median reduction %", round(pair["median_reduction_pct"], 2))
        for shim, count in (("count.so", 3), ("waits.so", 8)):
            blocks = profile["workloads"][shape][shim]
            require(len(blocks) == count, "missing profile block")
            for i, block in enumerate(blocks):
                require([(r["build"], r["jobs"]) for r in block] == order(i, False), "profile order")
            for name, jobs in order(0, False):
                rows = [r for block in blocks for r in block if (r["build"], r["jobs"]) == (name, jobs)]
                if shim == "count.so":
                    for r in rows:
                        t = r["total"]
                        require(t["read_bytes"] == spec["bytes"] and t["write"] == spec["matches"]
                                and t["thread_create"] == t["thread_join"] == (jobs if jobs > 1 else 0),
                                "unexpected IO or thread counts")
                    print("init, lock, cond calls", jobs, name, *[median(r["total"][k] for r in rows)
                          for k in ("mutex_init", "mutex_lock", "cond_wait")])
                else:
                    print("lock, cond, main cond ms", jobs, name,
                          *(f"{median(r[scope][key] for r in rows) / 1e6:.3f}"
                            for scope, key in (("total", "mutex_lock_ns"), ("total", "cond_wait_ns"),
                                               ("main", "cond_wait_ns"))))
    print("blockers:", *bench["decision"]["blockers"], sep="\n")


if __name__ == "__main__":
    for path in (list(map(Path, sys.argv[1:])) or sorted(HERE.glob("trial[12]"))):
        review(path)

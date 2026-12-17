"""Warm page cache, fresh-process CLI measurements. No build or network access."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess
from time import perf_counter_ns

APPS = ("yv-search", "process-batch")
ROUNDS = 12
PARSER = ("badUsage", "number", "validCommands", "run")


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def lines(path, names=None):
    rows = path.read_text(encoding="utf-8").splitlines()
    if names:
        chosen = []
        for i, x in enumerate(rows):
            if x.startswith(tuple(f"fn {n}(" for n in names)):
                chosen.extend(rows[i:rows.index("}", i)+1])
        rows = chosen
    return dict(physical=len(rows), code=sum(bool(x.strip()) and not x.lstrip().startswith("//")
                                               for x in rows))


def sample(argv, cwd, expected, iterations):
    start = perf_counter_ns()
    for _ in range(iterations):
        p = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if p.returncode != expected:
            raise RuntimeError((argv, p.returncode, expected))
    return round((perf_counter_ns()-start) / (1000*iterations), 3)


def compare(entries, expected, n):
    for cmd, directory in entries.values():
        sample(cmd, directory, expected, 3)
    raw = {k: [] for k in entries}
    for i in range(ROUNDS):
        for k in (list(entries) if i % 2 == 0 else list(reversed(entries))):
            raw[k].append(sample(*entries[k], expected, n))
    summary = {"launches_per_round_per_arm": n}
    for k, xs in raw.items():
        mid = median(xs)
        summary[k] = dict(median_us=round(mid, 3), mad_us=round(median(abs(x-mid) for x in xs), 3),
                          round_means_us=xs)
    summary["median_change_percent"] = round(100 * (median(raw["new"])/median(raw["old"])-1), 2)
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("compiler", "old_source", "new_source", "old_bin_dir", "new_bin_dir"):
        p.add_argument(k, type=Path)
    p.add_argument("--cpu", type=int, help="pin the benchmark and its children on Linux")
    opts = p.parse_args()
    if opts.cpu is not None:
        os.sched_setaffinity(0, {opts.cpu})
    yavo = opts.compiler.resolve(strict=True)
    roots = {k: getattr(opts, k+"_source").resolve(strict=True) for k in ["old", "new"]}
    bins = {k: getattr(opts, k+"_bin_dir").resolve(strict=True) for k in roots}
    result = dict(load_before=os.getloadavg(), cpu=opts.cpu, rounds=ROUNDS, compiler_sha256=digest(yavo),
                  std_args_lines=lines(roots["new"]/"std/args.yv"), apps={})
    os.environ["YAVO_NO_CACHE"] = "1"
    for cli in APPS:
        rel = f"examples/{cli}/main.yv"
        exe = {k: bins[k]/cli for k in roots}
        app = result["apps"][cli] = {}
        for k in roots:
            src = roots[k]/rel
            app[k] = dict(binary_bytes=exe[k].stat().st_size, binary_sha256=digest(exe[k]),
                          main_sha256=digest(src), main_lines=lines(src), parser_lines=lines(src, PARSER))
        app["check"] = compare({k: ([yavo, "check", rel], roots[k]) for k in roots}, 0, 7)
        for name, argv, status in (("help", ["--help"], 0), ("usage", ["--jobs", "02", "-j", "3"], 2)):
            app[name] = compare({k: ([exe[k], *argv], roots[k]) for k in roots}, status, 32)
    result["load_after"] = os.getloadavg()
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

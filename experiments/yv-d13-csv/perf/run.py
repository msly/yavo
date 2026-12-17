"""Offline D13 Linux native CLI benchmark. No production code or timing inside Python."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import resource
from statistics import median
import subprocess
import sys
import tempfile

from fixtures import CASES, MiB, GOLDEN, freeze, require, sha, space

HERE = Path(__file__).resolve().parent
SUPPORT = HERE.parents[2]
sys.path[:0] = [str(SUPPORT / "tools/ci"), str(SUPPORT / "experiments/yv-d9-ndjson/alloc")]
import perf_support
import count as d9

APP = "examples/csv-to-ndjson/main.yv"
LOCK = "989142c6e609f98e52653040df8e6623087006c03085244061d15de0b28a2199"
METER = SUPPORT / "tools/ci/perf_wait4.c"
ZIG_SHA = "58959f01285c05a74276f09327b551d42ed6006bf325a78dc661a024e314987b"
N = 5


def quiet(folder):
    space(folder)
    require(not perf_support.foreign_builds(perf_support.proc_table()), "foreign compiler active")


def spread(series):
    middle = median(series)
    return dict(p50=middle, mad=round(median(abs(x - middle) for x in series), 6),
                low=min(series), high=max(series))


def check_result(code, stderr, output, expected):
    require(code == expected["exit"] and stderr == expected["stderr"].encode(),
            f"expected {expected['exit']} {expected['stderr']!r}, got {code} {stderr[:200]!r}")
    if output != Path("/dev/full"):
        require(output.stat().st_size == expected["stdout_bytes"]
                and sha(output) == expected["stdout_sha256"], "stdout changed")


def measure(meter, exe, root, out, expected):
    quiet(root)
    args = [meter, root / "metric", out, root / "err", "90", "--", exe, "input.csv"]
    proc = subprocess.run(args, cwd=root, timeout=100)
    d = json.loads((root / "metric").read_bytes())
    require(not d["timed_out"] and not d["signal"] and proc.returncode == d["exit_code"],
            "abnormal exit or timeout")
    check_result(proc.returncode, (root / "err").read_bytes(), out, expected)
    r = d["rusage"]
    return dict(ms=round(1000 * d["elapsed_seconds"], 6), peak_kib=r["maxrss_kib"],
                cpu_ms=round(1000 * (r["system_seconds"] + r["user_seconds"]), 6),
                major_faults=r["major_faults"], involuntary=r["involuntary_context_switches"],
                exit=proc.returncode)


def separately_count(exe, folder, output, expected):
    # D9 allocator census with regular-file stdout, even on 64 MiB input.
    with tempfile.TemporaryFile(dir=folder) as side, output.open("wb") as sink:
        fd = side.fileno()
        p = subprocess.run([exe, "input.csv"], cwd=folder, stdout=sink, stderr=subprocess.PIPE,
                           env={**os.environ, "D9_COUNTS_FD": str(fd)}, pass_fds=(fd,), timeout=90)
        check_result(p.returncode, p.stderr, output, expected)
        side.seek(0)
        m, c, initial, resize, frees, requested, argv = map(int, side.readline().split())
        sites = {}
        for row in side:
            name, fresh, grow, size = row.decode().rsplit(maxsplit=3)
            # Correlated line mappings may map multiple sites into a shared label.
            current = sites.setdefault(name, [0, 0, 0])
            for i, amount in enumerate((fresh, grow, size)):
                current[i] += int(amount)
    fresh = m + c + initial
    require(sites and argv == 1 and fresh == frees + argv, (fresh, frees, argv))
    require(all(sum(counts[i] for counts in sites.values()) <= limit
                for i, limit in enumerate((fresh, resize, requested))), "unaccounted growth sites")
    return dict(calls=fresh + resize, requested=requested, fresh=fresh, resize=resize,
                free_nonnull=frees, malloc=m, calloc=c, realloc_null=initial, argv=argv, grow_sites=sites)


def limited_run(exe, folder, output, expected):
    # Proof separate from timing. Limit the native child only.
    bound = 16 * MiB

    def limit():
        resource.setrlimit(resource.RLIMIT_AS, (bound, bound))

    with output.open("wb") as sink:
        p = subprocess.run([exe, "input.csv"], cwd=folder, stdout=sink, stderr=subprocess.PIPE,
                           timeout=90, preexec_fn=limit)
    check_result(p.returncode, p.stderr, output, expected)
    return dict(rlimit_as=bound, exit=p.returncode, stdout_sha256=sha(output))


def run(args, work):
    root = args.root.resolve(strict=True)
    compiler, zig = args.yavo.resolve(strict=True), args.zig.resolve(strict=True)
    require(sha(GOLDEN) == LOCK and sha(zig) == ZIG_SHA, "oracle or Zig drift")
    proof = compiler.with_name("receipt.json")
    data = json.loads(proof.read_bytes())
    require(data["passed"] and all(data["checks"].values()) and data["zig"]["sha256"] == ZIG_SHA
            and data["s1_sha256"] == data["s2_sha256"] == sha(compiler), "invalid seed receipt")
    expected = json.loads(GOLDEN.read_bytes())
    quiet(work)
    # As in D9, only the unmodified native --release executable is timed.
    for k in list(os.environ):
        if k.startswith(("YAVO_", "ZIG_")):
            del os.environ[k]
    os.environ.update(YAVO_NO_CACHE="1", YAVO_HOME=str(zig.parents[2]), TMPDIR=str(work),
                      ZIG_GLOBAL_CACHE_DIR=str(work / "global"), ZIG_LOCAL_CACHE_DIR=str(work / "local"))
    if args.release:
        executable = args.release.resolve(strict=True)
    else:
        executable = work / "csv-to-ndjson"
        subprocess.run([compiler, "build", APP, "--release", "-o", executable], cwd=root, check=True)
    meter = work / "meter"
    subprocess.run(["cc", "-std=c17", "-O2", METER, "-o", meter], check=True)
    require(Path("/dev/full").is_char_device(), "Linux /dev/full required")
    d9.APP = APP
    probe, census = d9.build(root, compiler, zig, work)
    if args.release:
        require(sha(executable.with_suffix(".c")) == census["c"], "prebuilt C differs")
    sample_sources = [APP, "std/csv.yv", "std/json.yv", "std/args.yv"]
    metadata = dict(schema="yv-d13-csv/1", host=platform.machine(), kernel=platform.release(),
                    cpu_label=next(x.split(":", 1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines()
                                   if x.startswith("model name")),
                    cpu=sorted(os.sched_getaffinity(0)), locked_sha256=LOCK, warmups=1, retained=N,
                    command=["yavo", "build", APP, "--release", "-o", "csv-to-ndjson"],
                    run=["csv-to-ndjson", "input.csv"], meter_source=sha(METER), meter=sha(meter),
                    generator=sha(HERE / "fixtures.py"), runner=sha(Path(__file__)), release=sha(executable),
                    prebuilt_release=bool(args.release), seed_receipt=sha(proof), seed_c=data["c1"]["sha256"],
                    source_sha256={name: sha(root / name) for name in sample_sources},
                    count_build=census, counted_binary=sha(probe), cases={})
    for name in CASES:
        print("D13:", name, file=sys.stderr, flush=True)
        with tempfile.TemporaryDirectory(dir=work) as temp:
            folder = Path(temp)
            source = folder / "input.csv"
            current = freeze(name, source)
            require(current == expected[name], f"golden mismatch: {name}")
            initial = source.stat()
            out = Path("/dev/full") if name == "write-full" else folder / "output"
            row = dict(oracle=current, load_start=os.getloadavg())
            if name == "64MiB":
                row["bounded"] = limited_run(executable, folder, out, current)
            measure(meter, executable, folder, out, current)
            trials = [measure(meter, executable, folder, out, current) for _ in range(N)]
            row.update(samples=trials, load_end=os.getloadavg(),
                       summary={field: spread([s[field] for s in trials]) for field in ("ms", "peak_kib")})
            if current["exit"] == 0:
                row["summary"]["input_mib_s"] = round(current["bytes"] / MiB * 1000 / row["summary"]["ms"]["p50"], 4)
            row["allocation"] = separately_count(probe, folder, out, current)
            after = source.stat()
            require(after.st_ino == initial.st_ino and after.st_mtime_ns == initial.st_mtime_ns
                    and sha(source) == current["input_sha256"], "input mutated")
            metadata["cases"][name] = row
    require(sha(executable) == metadata["release"] and sha(probe) == metadata["counted_binary"],
            "benchmark binary changed")
    return metadata


def main():
    args = argparse.ArgumentParser(description=__doc__)
    for option in ("root", "yavo", "zig", "scratch"):
        args.add_argument("--" + option, type=Path, required=True)
    args.add_argument("--release", type=Path, help="reuse a native Release binary alongside its .c emission")
    args.add_argument("--cpu", type=int, default=max(os.sched_getaffinity(0)))
    parsed = args.parse_args()
    os.sched_setaffinity(0, {parsed.cpu})
    with tempfile.TemporaryDirectory(prefix="d13-perf-", dir=parsed.scratch.resolve()) as temp:
        print(json.dumps(run(parsed, Path(temp)), indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Linux paired first-build measurements. Run outside CI on an otherwise idle host."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import statistics
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[2] / "examples" / "adjacent"
APPS = ("order_check", "rle")
ORDER = "ABBA" + "BAAB"
VARIANT = {"A": "explicit", "B": "shared"}
INPUT = b"7 " * 499999 + b"7\n"
BUILD = ["build", "main.yv", "--release", "-o", "app"]
# Keep Python out of the measured wait4 child, especially for a small CLI.
# Kill the whole private process group on timeout. No shell or path search.
LAUNCHER = r"""
#define _GNU_SOURCE
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
int main(int argc, char **argv) {
    struct timespec a, b;
    struct rusage ru;
    int status;
    if (argc < 3 || clock_gettime(CLOCK_MONOTONIC, &a)) return 124;
    pid_t p = fork();
    if (p < 0) return 125;
    if (p == 0) { execv(argv[2], argv + 2); _exit(126); }
    if (wait4(p, &status, 0, &ru) != p || clock_gettime(CLOCK_MONOTONIC, &b)) return 127;
    if (!WIFEXITED(status)) return 128;
    FILE *fp = fopen(argv[1], "wx");
    if (!fp) return 129;
    fprintf(fp, "%lld %ld\n", (b.tv_sec-a.tv_sec)*1000000000LL+b.tv_nsec-a.tv_nsec,
            ru.ru_maxrss);
    if (fclose(fp)) return 130;
    return WEXITSTATUS(status);
}
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(args, cwd, env, data=b"", expect=(0, b"", b""), measure=None):
    if measure:
        args = [cwd.parent / "launcher", measure, *args]
    p = sp.Popen(args, cwd=cwd, env=env, start_new_session=True,
                 stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE)
    try:
        stdout, stderr = p.communicate(data, timeout=300)
    except sp.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        raise
    if (p.returncode, stdout, stderr) != expect:
        raise RuntimeError(f"{args}: {p.returncode} {stdout[:300]!r} {stderr[:300]!r}")
    if measure:
        ns, kib = map(int, (cwd / measure).read_text().split())
        if ns <= 0 or kib <= 0:
            raise RuntimeError("missing Linux timing/RSS measurement")
        return {"elapsed_ms": ns / 1e6, "maxrss_kib": kib}


def sources(app, variant):
    entry = (EXAMPLES if variant == "shared" else HERE / "explicit") / (app + ".yv")
    data = {"main.yv": entry.read_bytes(), "numbers.yv": (EXAMPLES / "numbers.yv").read_bytes()}
    if variant == "shared":
        data["adjacent.yv"] = (EXAMPLES / "adjacent.yv").read_bytes()
    return data


def project(root, name, files):
    work = root / name
    work.mkdir()
    for filename, data in files.items():
        (work / filename).write_bytes(data)
    env = {"PATH": os.environ["PATH"], "LC_ALL": "C",
           "YAVO_HOME": str(Path(os.environ.get("YAVO_HOME", "~/.yavo")).expanduser().resolve()),
           "YAVO_NO_CACHE": "1", "ZIG_GLOBAL_CACHE_DIR": str(root / "global")}
    for key in ("HOME", "TMPDIR", "ZIG_LOCAL_CACHE_DIR", "YAVO_CACHE_DIR"):
        directory = work / key
        directory.mkdir()
        env[key] = str(directory)
    return work, env


def compare(app, exe, work, env):
    order = app == "order_check"
    run([exe], work, env, b"2 2 5 5 5 1 9\n",
        (1, b"", b"pair 5: 5 > 1\n") if order else (0, b"2 2\n5 3\n1 1\n9 1\n", b""))
    run([exe], work, env, b"8 -1 nope\n", (2, b"", b"invalid integer at field 3\n"))
    run([exe], work, env, b"", (0, b"ok\n" if order else b"", b""))
    run([exe], work, env, b"-7\n", (0, b"ok\n" if order else b"-7 1\n", b""))


def measure(compiler, root, strip):
    files = {(app, variant): sources(app, variant) for app in APPS for variant in VARIANT.values()}
    launcher = root / "launcher.c"
    launcher.write_text(LAUNCHER)
    sp.run(["gcc", "-O2", launcher, "-o", root / "launcher"], check=True)
    work, env = project(root, "warmup", {"main.yv": b'fn main() { println("warm") }\n'})
    status = sp.check_output([compiler, "toolchain", "status"], env=env, cwd=work, text=True)
    tool = re.search(r"C toolchain: zig (\S+) \((.+)\)", status)
    if not tool:
        raise RuntimeError("unexpected locked Zig status: " + status)
    run([compiler, *BUILD], work, env)
    run([work / "app"], work, env, expect=(0, b"warm\n", b""))
    cache, warm = root / "global", root / "warm"
    cache.rename(warm)
    if not any(warm.rglob("*")):
        raise RuntimeError("empty Zig warmup")
    rows = []
    for app in APPS:
        for i, key in enumerate(ORDER):
            variant = VARIANT[key]
            work, env = project(root, f"sample-{len(rows):02}", files[app, variant])
            # Copy the *same* warm Zig runtime into the same pathname, but never
            # carry a measured project's objects or cache entries into the next build.
            shutil.copytree(warm, cache)
            load = os.getloadavg()
            build = run([compiler, *BUILD], work, env, measure="build.stats")
            if any((work / "YAVO_CACHE_DIR").iterdir()):
                raise RuntimeError("unexpected Yavo cache write")
            raw, exe = work / "app", work / "stripped"
            run([strip, "--strip-all", "-o", exe, raw], work, env)
            compare(app, exe, work, env)
            runtime = run([exe], work, env, INPUT, (0, b"ok\n" if app == "order_check"
                          else b"7 500000\n", b""), measure="run.stats")
            rows.append({"app": app, "variant": variant, "index": i, "load_before": load,
                         "build": build, "runtime": runtime, "release_bytes": raw.stat().st_size,
                         "stripped_bytes": exe.stat().st_size, "load_after": os.getloadavg()})
            print(app, i + 1, variant, build, runtime["maxrss_kib"], exe.stat().st_size,
                  file=sys.stderr, flush=True)
            shutil.rmtree(cache)  # exclusively owned, inside TemporaryDirectory
    summary = {}
    for app, variant in files:
        subset = [r for r in rows if r["app"] == app and r["variant"] == variant]
        summary[app + "/" + variant] = {
            "samples": len(subset),
            "source_sha256": {k: digest(v) for k, v in files[app, variant].items()},
            "median_build_ms": statistics.median(r["build"]["elapsed_ms"] for r in subset),
            "median_build_maxrss_kib": statistics.median(r["build"]["maxrss_kib"] for r in subset),
            "median_run_maxrss_kib": statistics.median(r["runtime"]["maxrss_kib"] for r in subset),
            "stripped_sizes": sorted(set(r["stripped_bytes"] for r in subset)),
        }
    quota = Path("/sys/fs/cgroup/cpu.max")
    cpu = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith(("model name", "Hardware"))), "unknown")
    return {
        "schema": "yavo-a4-first-build/1", "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "script_sha256": digest(Path(__file__).read_bytes()), "compiler_sha256": digest(compiler.read_bytes()),
        "zig_version": tool[1], "zig_sha256": digest(Path(tool[2]).read_bytes()),
        "strip": sp.check_output([strip, "--version"], text=True).splitlines()[0],
        "host": {"arch": platform.machine(), "kernel": platform.release(), "cpu": cpu,
                 "scratch_fs": sp.check_output(["stat", "-f", "-c", "%T", root], text=True).strip(),
                 "affinity_cpus": len(os.sched_getaffinity(0)),
                 "cgroup_cpu_max": quota.read_text().strip() if quota.exists() else None},
        "order_per_cli": ORDER, "variant": VARIANT, "command": ["yavo", *BUILD],
        "runtime_input": {"items": 500000, "bytes": len(INPUT), "sha256": digest(INPUT)},
        "method": [
            "First build in each fresh project; YAVO_NO_CACHE=1, empty local caches and one restored warm Zig runtime.",
            "CLOCK_MONOTONIC fork-to-wait4; Linux ru_maxrss in KiB for the waited child, not a simultaneous tree sum.",
            "Strip --strip-all after the release build. Run the stripped CLI with 500,000 sevens, including parsing and I/O.",
            "Runtime elapsed includes parent stdin delivery. Load averages are host 1/5/15 minute observations.",
            "Single-host descriptive observations only; no general performance claims.",
        ],
        "summary": summary, "observations": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("requires Linux, gcc and GNU strip")
    strip = shutil.which("strip")
    if not strip:
        parser.error("strip not found")
    with tempfile.TemporaryDirectory(prefix="yavo-a4-") as scratch:
        result = measure(args.compiler.resolve(), Path(scratch), strip)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Linux paired log-stats experiment: verify independently, then time native binaries."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

import cases

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools/ci"))
import perf_support as perf  # noqa: E402

BASE = "985e28dcf6b1dc53277de95e7d7e3cdd9abdba2d"
BASE_SOURCE = "2cea7b00899eac028fd9257ba55cadf859cf41f6a00ba8ef06bf55a893dcbf88"
GOLDEN = "d0c37ef6653eef3649f991fa71a73313ea2e6ac418562b4dfd39095cb0e1cb4e"
METER = ROOT / "tools/ci/perf_wait4.c"
LOCK = ROOT / "compiler/toolchain.lock"
ARMS = ("before", "after")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def bindings():
    files = [HERE / "run.py", HERE / "cases.py", cases.GOLDEN, LOCK, METER,
             ROOT / "tools/ci/perf_support.py"]
    return {str(path.relative_to(ROOT)): perf.digest(path) for path in files}


def environment():
    return {key: value for key, value in os.environ.items()
            if not key.startswith(("YAVO_", "ZIG_", "LD_")) or key == "YAVO_HOME"}


def prepare(args):
    require(perf.digest(args.before_source) == BASE_SOURCE, "not the frozen before source")
    folder = args.folder.resolve()
    folder.mkdir(parents=True)
    inputs = folder / "cases"
    inputs.mkdir()
    cases.write_inputs(inputs)
    env = environment()
    home = Path(env.get("YAVO_HOME", Path.home() / ".yavo"))
    version, = (line.split("=", 1)[1].strip() for line in LOCK.read_text().splitlines()
                if line.startswith("zig_version = "))
    zig = home / "toolchains" / f"zig-{platform.machine()}-linux-{version}" / "zig"
    require(subprocess.check_output([zig, "version"], env=env).decode().strip() == version,
            "Zig version differs from lock")
    # Keep the repository's existing C meter unchanged; only its child stdin
    # source differs. It measures the executable, never the parent Python RSS.
    text = METER.read_text()
    marker = 'open("/dev/null", O_RDONLY)'
    require(text.count(marker) == 1, "unexpected meter stdin setup")
    meter_c = folder / "stdin_meter.c"
    meter_c.write_text(text.replace(marker, "dup(STDIN_FILENO)"))
    meter = folder / "meter"
    subprocess.run([zig, "cc", "-std=c17", "-O2", "-target",
                    f"{platform.machine()}-linux-musl", meter_c, "-o", meter], check=True, env=env)
    record = {"baseline": BASE, "bindings": bindings(), "meter": perf.digest(meter),
              "zig": {"version": version, "sha256": perf.digest(zig)}, "arms": {}}
    for arm in ARMS:
        source = getattr(args, arm + "_source").resolve()
        compiler = getattr(args, arm + "_compiler").resolve()
        work = folder / arm
        work.mkdir()
        app = work / "main.yv"
        shutil.copyfile(source, app)
        command = ["build", "main.yv", "-o", "log-stats", "--release"]
        subprocess.run([compiler, *command], cwd=work, check=True, env=env, timeout=180)
        exe = work / "log-stats"
        require(exe.read_bytes()[:4] == b"\x7fELF", "expected a native Linux executable")
        passed = cases.check(exe, inputs)
        record["arms"][arm] = {
            "argv": command, "compiler": perf.digest(compiler), "source": perf.digest(app),
            "binary": perf.digest(exe), "bytes": exe.stat().st_size, "correctness": passed,
        }
    cases.verify_inputs(inputs)
    perf.save(folder / "pair.json", record)
    print(json.dumps(record, indent=2))


def verify_pair(folder, record):
    require(record["bindings"] == bindings(), "meter, harness, lock or oracle changed")
    require(record["meter"] == perf.digest(folder / "meter"), "changed meter")
    for arm in ARMS:
        meta = record["arms"][arm]
        require(meta["binary"] == perf.digest(folder / arm / "log-stats"), "changed executable")
        require(meta["source"] == perf.digest(folder / arm / "main.yv"), "changed source")
    cases.verify_inputs(folder / "cases")


def identity(path):
    s = path.stat()
    return (s.st_dev, s.st_ino, s.st_size, s.st_ctime_ns, s.st_mtime_ns)


def foreign():
    return sorted({b["comm"] for b in perf.foreign_builds(perf.proc_table())})


def cpu_ticks():
    values = Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    # Aggregate busy + stolen ticks, excluding idle, iowait and duplicated guest ticks.
    return sum(int(values[i]) for i in (0, 1, 2, 5, 6, 7))


def trial(folder, path, arm, cpu, temp, wanted, stamp):
    meter = folder / "meter"
    exe = folder / arm / "log-stats"
    require(identity(path) == stamp, "timed input changed")
    busy = set(foreign())
    usage, stdout, stderr = (temp / n for n in ("usage", "out", "err"))
    command = ["taskset", "-c", str(cpu), meter, usage, stdout, stderr, "60",
               "--", exe, *wanted["args"]]
    before = os.getloadavg()
    ticks = cpu_ticks()
    start = time.monotonic()
    with path.open("rb") as src, subprocess.Popen(command, stdin=src, env=environment()) as child:
        while True:
            try:
                child.wait(timeout=0.05)
                break
            except subprocess.TimeoutExpired:
                busy.update(foreign())
    duration = time.monotonic() - start
    ticks = cpu_ticks() - ticks
    busy.update(foreign())
    require(identity(path) == stamp, "timed input changed")
    result = subprocess.CompletedProcess(command, child.returncode, stdout.read_bytes(), stderr.read_bytes())
    cases.compare(arm, result, wanted)
    row = json.loads(usage.read_bytes())
    require(row["exit_code"] == child.returncode and not row["timed_out"], "meter error")
    ru = row["rusage"]
    child_cpu = ru["user_seconds"] + ru["system_seconds"]
    # Allow two ticks of quantization between kernel counters and wait4.
    extra = (ticks - 2) / os.sysconf("SC_CLK_TCK") - child_cpu
    return {"arm": arm, "ms": row["elapsed_seconds"] * 1000,
            "rss_kib": ru["maxrss_kib"], "user_s": ru["user_seconds"],
            "system_s": ru["system_seconds"], "loadavg": before,
            "other_busy_cores": round(max(0, extra / duration), 3),
            "foreign_builds": sorted(busy), "supervisor_rss_bytes": row["supervisor_rss_before_fork_bytes"],
            "exit": result.returncode, "stdout": result.stdout.decode(), "stderr": result.stderr.decode()}


def stats(values):
    median = statistics.median(values)
    return {"median": median, "min": min(values), "max": max(values),
            "mad": statistics.median(abs(v - median) for v in values),
            "stddev": statistics.pstdev(values)}


def summary(pairs):
    require(len(pairs) >= 5, "need at least five paired rounds")
    for index, pair in enumerate(pairs):
        require(tuple(row["arm"] for row in pair) == ARMS[::1 if index % 2 == 0 else -1],
                "bad order or incomplete pair")
    rows = [row for pair in pairs for row in pair]
    data = {arm: {field: stats([row[field] for row in rows if row["arm"] == arm])
                  for field in ("ms", "rss_kib")} for arm in ARMS}
    old, new = (data[arm]["ms"]["median"] for arm in ARMS)
    reasons = []
    if any(row["foreign_builds"] for row in rows):
        reasons.append("concurrent build")
    if any(row["other_busy_cores"] > .5 for row in rows):
        reasons.append("background CPU or steal")
    if any(row["rss_kib"] <= 0 for row in rows):
        reasons.append("unavailable peak RSS")
    if any(data[arm]["ms"]["mad"] > .10 * data[arm]["ms"]["median"] for arm in ARMS):
        reasons.append("high dispersion")
    data.update(elapsed_reduction_pct=100 * (1 - new / old), speedup=old / new,
                inconclusive=reasons)
    return data


def measure(args):
    folder = args.folder.resolve()
    record = json.loads((folder / "pair.json").read_bytes())
    verify_pair(folder, record)
    cpus = sorted(os.sched_getaffinity(0))
    cpu = cpus[-1] if args.cpu is None else args.cpu
    require(cpu in cpus, "CPU not available")
    require(args.pairs >= 5, "need at least five pairs")
    require(not args.output.exists(), "refusing to replace an existing result")
    if len(cpus) > 1:
        os.sched_setaffinity(0, set(cpus) - {cpu})  # observer only
    report = {"schema": "yv-d1-log-stats/1", "pair": record, "input": cases.manifest()[cases.TIMED],
              "started_unix_ns": time.time_ns(), "requested_pairs": args.pairs,
              "cpu": cpu, "allowed_cpus": cpus, "kernel": platform.release(),
              "cpu_model": next((line.split(":", 1)[1].strip()
                                  for line in Path("/proc/cpuinfo").read_text().splitlines()
                                  if line.startswith("model name")), "unknown"),
              "load_before": os.getloadavg(), "warmups": [], "pairs": [], "status": "incomplete"}
    path = folder / "cases" / cases.TIMED
    stamp = identity(path)
    with tempfile.TemporaryDirectory() as temp:
        try:
            require(not foreign(), "active outside build; defer paired sampling")
            for group, count in (("warmups", 2), ("pairs", args.pairs)):
                for index in range(count):
                    pair = []
                    report[group].append(pair)
                    for arm in ARMS[::1 if index % 2 == 0 else -1]:
                        pair.append(trial(folder, path, arm, cpu, Path(temp), report["input"], stamp))
            verify_pair(folder, record)
            report["summary"] = summary(report["pairs"])
            report["status"] = "inconclusive" if report["summary"]["inconclusive"] else "measured"
        except Exception as exc:
            report["error"] = str(exc)
            raise
        finally:
            report["finished_unix_ns"] = time.time_ns()
            report["load_after"] = os.getloadavg()
            perf.save(args.output, report)
    print(json.dumps(report["summary"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("check")
    check.add_argument("binary", type=Path)
    build = sub.add_parser("prepare")
    build.add_argument("folder", type=Path)
    for arm in ARMS:
        build.add_argument(arm + "_compiler", type=Path)
        build.add_argument(arm + "_source", type=Path)
    bench = sub.add_parser("measure")
    bench.add_argument("folder", type=Path)
    bench.add_argument("output", type=Path)
    bench.add_argument("--pairs", type=int, default=6)
    bench.add_argument("--cpu", type=int)
    args = parser.parse_args()
    require(sys.platform == "linux", "Linux required")
    require(perf.digest(cases.GOLDEN) == GOLDEN, "frozen oracle changed")
    if args.cmd == "check":
        with tempfile.TemporaryDirectory() as temp:
            cases.write_inputs(Path(temp))
            print(f'{cases.check(args.binary.resolve(), Path(temp))} frozen cases passed')
    elif args.cmd == "prepare":
        prepare(args)
    else:
        measure(args)


if __name__ == "__main__":
    main()

"""Linux, Python 3.11+. Verify independent NDJSON fixtures and measure Release scaling."""
import argparse
import json
import os
from pathlib import Path
import platform
import select
import subprocess
import sys
import tempfile
import time

import fixtures as fx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks/yv-d1"))
import run as d1  # Reuse the frozen observer helpers; never change D1's meter or truth.

GOLDEN = Path(__file__).with_name("golden.json")
DIGEST = "4d4ccc8b994b2c85f9bfa4c95365dcf62eae4f8ca59db771076e50890474a53c"
CAP = 16 * 1024**2
require = d1.require
digest = d1.perf.digest


def verify(folder=None):
    require(digest(GOLDEN) == DIGEST, "changed golden.json")
    manifest = json.loads(GOLDEN.read_bytes())
    require(fx.manifest(folder) == manifest, "generator or independent oracle disagrees with freeze")
    return manifest["scales"]


def handshake(command, data):
    # Keep stdin open; a program which waits for the next record or EOF must fail.
    prefix, rest = data.split(b"\n", 1)
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=d1.environment(), bufsize=0) as child:
        try:
            child.stdin.write(prefix + b"\n")
            seen = b""
            while len(seen) < len(b"id\n0\n"):
                require(select.select([child.stdout], [], [], 5)[0], "no first row before EOF")
                block = os.read(child.stdout.fileno(), 128)
                require(block, "exited before first row")
                seen += block
            require(seen == b"id\n0\n" and child.poll() is None, "early output mismatch")
            out, err = child.communicate(input=rest, timeout=10)
            return subprocess.CompletedProcess(command, child.returncode, seen + out, err)
        finally:
            if child.poll() is None:
                child.kill()


def check(binary, folder):
    failures = []
    passed = []
    for c in fx.checks():
        command = [binary, *c.argv]
        options = dict(stderr=subprocess.PIPE, timeout=30, env=d1.environment())
        if c.stream == "before-eof":
            result = handshake(command, c.data)
        elif c.stream == "directory":
            fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                result = subprocess.run(command, stdin=fd, stdout=subprocess.PIPE, **options)
            finally:
                os.close(fd)
        elif c.stream == "full":
            with open("/dev/full", "wb", buffering=0) as sink:
                result = subprocess.run(command, input=c.data, stdout=sink, **options)
        else:
            result = subprocess.run(command, input=c.data, stdout=subprocess.PIPE, **options)
        out = b"" if result.stdout is None else result.stdout
        if (result.returncode, out, result.stderr) != (c.code, c.stdout, c.stderr):
            failures.append(f"{c.name}: exit {result.returncode}, stdout {out[:96]!r}, "
                            f"stderr {result.stderr[:96]!r}")
        else:
            passed.append(c.name)
    require(not failures, "CLI mismatches:\n" + "\n".join(failures))
    return passed


def compare(name, folder, code, expected):
    out = folder / "stdout"
    err = (folder / "stderr").read_bytes()
    require(code == expected["exit"] and err == expected["stderr"].encode(),
            f"{name}: exit {code}, stderr {err[:128]!r}")
    require(out.stat().st_size == expected["stdout_bytes"] and digest(out) == expected["stdout"],
            f"{name}: CSV bytes differ from golden output")


def run_once(binary, folder, name, expected, cap=None):
    command = [binary, *expected["args"]]
    if cap:
        require(cap < min(expected["bytes"], expected["stdout_bytes"]), "ineffective cap")
        command = ["prlimit", f"--as={cap}:{cap}", "--", *command]
    with (folder / name).open("rb") as stdin, (folder / "stdout").open("wb") as out, \
            (folder / "stderr").open("wb") as err:
        p = subprocess.run(command, stdin=stdin, stdout=out, stderr=err, timeout=120,
                           env=d1.environment())
    compare(name, folder, p.returncode, expected)


def sample(binary, folder, meter, cpu, name, expected):
    path = folder / name
    stamp = d1.identity(path)
    usage = folder / "usage"
    usage.unlink(missing_ok=True)
    command = ["taskset", "-c", str(cpu), meter, usage, folder / "stdout", folder / "stderr",
               "120", "--", binary, *expected["args"]]
    overlap = set(d1.foreign())
    load = os.getloadavg()
    start = time.monotonic()
    ticks = d1.cpu_ticks()
    with path.open("rb") as src, subprocess.Popen(command, stdin=src, env=d1.environment()) as p:
        while True:
            try:
                p.wait(timeout=0.05)
                break
            except subprocess.TimeoutExpired:
                overlap.update(d1.foreign())
    ticks = d1.cpu_ticks() - ticks
    wall = time.monotonic() - start
    overlap.update(d1.foreign())
    require(d1.identity(path) == stamp, f"{name}: input changed during trial")
    compare(name, folder, p.returncode, expected)
    reading = json.loads(usage.read_bytes())
    require(reading["exit_code"] == 0 and not reading["timed_out"]
            and reading["signal"] == 0, f"{name}: meter failure")
    ru = reading["rusage"]
    child_cpu = ru["user_seconds"] + ru["system_seconds"]
    extra = (ticks - 2) / os.sysconf("SC_CLK_TCK") - child_cpu
    return {"case": name, "ms": reading["elapsed_seconds"] * 1000, "rss_kib": ru["maxrss_kib"],
            "cpu_s": child_cpu, "loadavg": load, "foreign_builds": sorted(overlap),
            "other_busy_cores": round(max(0, extra / wall), 3)}


def measurement(args, folder, scales):
    cpu = max(os.sched_getaffinity(0))
    if len(os.sched_getaffinity(0)) > 1:
        os.sched_setaffinity(0, os.sched_getaffinity(0) - {cpu})
    require(not d1.foreign(), "defer until builds finish")
    pair = args.pair.resolve()
    record = json.loads((pair / "pair.json").read_bytes())
    d1.verify_pair(pair, record)
    meter = pair / "meter"
    meter_sha = digest(meter)
    report = {"schema": "yv-d2-ndjson/1", "cpu": cpu, "kernel": platform.release(),
              "cpu_model": d1.perf.host_record()["cpu_model"], "meter": meter_sha,
              "started_unix_ns": time.time_ns(), "warmups": [], "samples": [],
              "source": digest(args.source), "log_pair": digest(pair / "pair.json")}
    names = list(scales)
    for n in range(7):
        order = names if n % 2 else names[::-1]
        for name in order:
            row = sample(args.binary, folder, meter, cpu, name, scales[name])
            report["samples" if n else "warmups"].append(row)
    require(digest(meter) == meter_sha, "changed meter")
    summary = {}
    for name in names:
        rows = [r for r in report["samples"] if r["case"] == name]
        stats = {k: d1.stats([r[k] for r in rows]) for k in ("ms", "rss_kib")}
        stats["timing_noisy"] = (any(r["foreign_builds"] or r["other_busy_cores"] > .5 for r in rows)
                                 or stats["ms"]["mad"] > .10 * stats["ms"]["median"])
        stats["rss_complete"] = all(r["rss_kib"] > 0 for r in rows)
        summary[name] = stats
    report.update(summary=summary, finished_unix_ns=time.time_ns())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="mode")
    for mode in ("check", "measure"):
        p = sub.add_parser(mode)
        p.add_argument("binary", type=Path)
        if mode == "measure":
            p.add_argument("pair", type=Path, help="folder produced by YV-D1 prepare")
            p.add_argument("--source", type=Path, default=ROOT / "examples/ndjson-to-csv/main.yv")
            p.add_argument("output", type=Path, help="new report file")
    args = parser.parse_args()
    args.binary = args.binary.resolve(strict=True)
    binary_sha = digest(args.binary)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        scales = verify(folder)
        probe = check(args.binary, folder)
        print(f"{len(probe)} CLI checks passed", flush=True)
        for name, expected in scales.items():
            require(digest(folder / name) == expected["stdin"], "frozen input mismatch")
            run_once(args.binary, folder, name, expected)
        run_once(args.binary, folder, "64MiB", scales["64MiB"], CAP)
        print(f"{len(scales)} scales passed; 64 MiB under {CAP} bytes RLIMIT_AS", flush=True)
        if args.mode == "measure":
            report = measurement(args, folder, scales)
            for name, expected in scales.items():
                require(digest(folder / name) == expected["stdin"], "input changed")
            require(digest(args.binary) == binary_sha, "binary changed")
            report.update(binary=binary_sha, golden=DIGEST, harness=digest(__file__),
                          d1_bindings=d1.bindings(), checks=probe, scales=scales,
                          large_rlimit_as_bytes=CAP)
            with args.output.open("x") as out:
                print(json.dumps(report, indent=2), file=out)
            print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()

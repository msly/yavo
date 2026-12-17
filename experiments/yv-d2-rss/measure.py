"""Linux: separate wait4 peak from retained memory of an idle live reader."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import termios
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks/yv-d1"))
import run as d1
import cases

MIB = 1 << 20
ROUNDS = 6
require = d1.require


def checkpoint(proc):
    # The child is sleeping in read(0) with the stdin pipe drained. It has
    # completed all prior records (and appended a partial one, if any).
    root = Path("/proc") / str(proc.pid)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        require(proc.poll() is None, "premature EOF")
        queued = fcntl.ioctl(proc.stdin.fileno(), termios.FIONREAD, bytes(4))
        if queued == bytes(4) and (root / "wchan").read_text().strip() == "pipe_read":
            break
        time.sleep(.002)
    else:
        raise RuntimeError("cannot observe blocked stdin; need Linux /proc wchan access")
    rollup = (root / "smaps_rollup").read_text().splitlines()
    return [int(next(line for line in rollup if line.startswith(k)).split()[1])
            for k in ("Rss:", "Anonymous:")]


def retained(exe, size):
    proc = subprocess.Popen([exe, "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=d1.environment())
    try:
        rows = []
        for payload in (b"INFO warm\n" * 64, b"WARN " + b"x" * (size + 17),
                        b"\r\n", b"INFO ok\n", b"INFO ok\n", b"INFO ok\n" * 4096):
            proc.stdin.write(payload)
            proc.stdin.flush()
            rows.append(checkpoint(proc))
        out, err = proc.communicate(timeout=10)
        require((proc.returncode, out, err) ==
                (0, b"DEBUG=0 INFO=4162 WARN=1 ERROR=0 malformed=0\n", b""),
                "unexpected paused CLI result")
        return rows
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def fixture(path, tiles, outlier=0):
    with path.open("xb") as stream:
        if outlier:
            stream.write(b"WARN " + b"x" * (outlier + 17) + b"\r\n")
        chunk = cases.mixed_tile() * 64
        for _ in range(tiles // 64):
            stream.write(chunk)
    path.chmod(0o400)
    require(tiles % 64 == 0, "whole tiles only")
    stdout = (f"DEBUG={3*tiles} INFO={4*tiles} WARN={2*tiles+int(bool(outlier))} "
              f"ERROR={4*tiles} malformed={3*tiles}\n")
    return {"args": ["-"], "exit": 0, "stdout": stdout, "stderr": "",
            "sha256": d1.perf.digest(path), "bytes": path.stat().st_size}


def run(pair, binary, temp):
    record = json.loads((pair / "pair.json").read_bytes())
    d1.verify_pair(pair, record)
    require(d1.perf.digest(cases.GOLDEN) == d1.GOLDEN, "bad D1 truth")
    require(not d1.foreign(), "other build in progress")
    cpu = max(os.sched_getaffinity(0))
    if len(os.sched_getaffinity(0)) > 1:
        os.sched_setaffinity(0, os.sched_getaffinity(0) - {cpu})
    paths = {"old": pair / "before/log-stats", "d1": pair / "after/log-stats", "trim": binary}
    for key, exe in paths.items():
        (temp / key).mkdir()
        (temp / key / "log-stats").symlink_to(exe)
        require(cases.check(exe, pair / "cases") == 19, "D1 functional gate changed")
    (temp / "meter").symlink_to(pair / "meter")
    report = {"cpu": cpu, "rounds": ROUNDS, "binaries": {k: d1.perf.digest(v) for k, v in paths.items()},
              "meter": record["meter"], "peak_fields": ["ms", "wait4_kib", "other_busy_cores", "busy"],
              "live_fields": ["rss_kib", "anon_kib"], "phases": ["warm", "partial", "lf", "short1",
              "short2", "short4098"], "peak": {}, "live": {}}
    for name, tiles, outlier in [("short1", 1024, 0), ("short2", 32768, 0),
                                  ("short3", 131072, 0), ("frozen", 0, 0),
                                  ("outlier16", 32768, 16 * MIB)]:
        if name == "frozen":
            path = pair / "cases" / cases.TIMED
            wanted = cases.manifest()[cases.TIMED]
        else:
            path = temp / name
            wanted = fixture(path, tiles, outlier)
        stamp = d1.identity(path)
        arms = ["old", "d1", "trim"] if name == "frozen" else ["d1", "trim"]
        data = report["peak"][name] = {"input": wanted, "samples": {a: [] for a in arms}}
        for i in range(-2, ROUNDS):
            for arm in arms[::1 if i % 2 == 0 else -1]:
                row = d1.trial(temp, path, arm, cpu, temp, wanted, stamp)
                if i >= 0:
                    data["samples"][arm].append([round(row["ms"], 3), row["rss_kib"],
                                                 row["other_busy_cores"], row["foreign_builds"]])
        require(wanted["sha256"] == d1.perf.digest(path), "fixture changed")
        if name != "frozen":
            path.unlink()
        print(name, data["samples"], flush=True)
    for size in (4, 16):
        live = report["live"][size] = {a: [] for a in paths}
        for i in range(ROUNDS):
            for arm in list(paths)[::1 if i % 2 == 0 else -1]:
                live[arm].append(retained(paths[arm], size * MIB))
        print(size, "MiB live profiles complete", flush=True)
    d1.verify_pair(pair, record)
    require(report["binaries"]["trim"] == d1.perf.digest(binary), "trim binary changed")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", type=Path, help="verified original D1 pair from run.py prepare")
    parser.add_argument("trim", type=Path, help="same D1 app with just the reader trim")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    require(not args.output.exists(), "new output path required")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as scratch:
        measured = run(args.pair.resolve(), args.trim.resolve(), Path(scratch))
    with args.output.open("x") as out:
        json.dump(measured, out, separators=(",", ":"))
        out.write("\n")

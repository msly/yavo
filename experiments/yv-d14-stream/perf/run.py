"""Linux-only D14 replay: equal frozen bytes, native CLI, isolated measurements."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import itertools
import json
import os
from pathlib import Path
import platform
import resource
from statistics import median
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
D13 = ROOT / "experiments/yv-d13-csv/perf"
METER = ROOT / "tools/ci/perf_wait4.c"
sys.path[:0] = [str(D13), str(ROOT / "tools/ci")]
from fixtures import GOLDEN, MiB, freeze, require, sha, space
import perf_support

LOCK = "989142c6e609f98e52653040df8e6623087006c03085244061d15de0b28a2199"
OLD_RELEASE = "1d6cb50772f7911e6465d6bf1cacc75a243481c06b39134068c4275679a8fd38"
OLD_C = "200312e4b8e2fe0183932d49b44e9fc70acc75b3f0cb8de43641e04e45bb13c5"
ARMS = ("d13_file", "d14_file", "d14_pipe")
CAT = Path("/usr/bin/cat")
NAME = "input.csv"


def quiet(work):
    space(work)
    require(os.statvfs(work).f_favail > 150_032, "inode guard")
    require(not perf_support.foreign_builds(perf_support.proc_table()), "concurrent build")


def build_tools(work):
    # Replace /dev/null by the inherited fd in a *private* copy; no CI changes.
    source = METER.read_text()
    old = 'int in = open("/dev/null", O_RDONLY);'
    require(source.count(old) == 1, "wait4 source changed")
    (work / "meter.c").write_text(source.replace(old, "int in = dup(STDIN_FILENO);"))
    sp.run(["cc", "-std=c17", "-O2", "meter.c", "-o", "meter"], cwd=work, check=True)
    sp.run(["cc", "-std=gnu17", "-O2", "-Wall", "-Werror", "-fPIC", "-shared",
            HERE / "path_calls.c", "-ldl", "-o", "path_calls.so"], cwd=work, check=True)


def self_io():
    # One os.read, whose effect is visible in the next snapshot.
    with open("/proc/self/io", "rb", buffering=0) as f:
        raw = f.read(4096)
    values = {k: int(v) for k, v in (line.split(": ") for line in raw.decode().splitlines())}
    return values, len(raw)


def kernel_wait(p):
    # Linux /proc/self/io includes exactly the children already reaped.
    # No other threads, child waits or I/O between the two samples.
    deadline = time.monotonic() + 90
    while os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is None:
        if time.monotonic() > deadline:
            p.kill()
            raise TimeoutError(p.args)
        time.sleep(.001)
    before, n = self_io()
    require(p.wait() == 0, f"bad exit: {p.returncode}")
    after, _ = self_io()
    before["rchar"] += n
    before["syscr"] += 1
    return {k: after[k] - before[k] for k in ("rchar", "wchar", "syscr", "syscw")}


@contextmanager
def feed(pipe, helper, cwd, counts):
    if not pipe:
        yield sp.DEVNULL
        return
    affinity = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, {helper})
        cat = sp.Popen([CAT, NAME], cwd=cwd, stdin=sp.DEVNULL, stdout=sp.PIPE)
    finally:
        os.sched_setaffinity(0, affinity)
    with cat:
        try:
            counts["pipe_capacity"] = fcntl.fcntl(cat.stdout, fcntl.F_GETPIPE_SZ)
            yield cat.stdout
        finally:
            cat.stdout.close()
        counts["producer_proc"] = kernel_wait(cat)


def verify(folder, expected):
    out = folder / "out"
    require((folder / "err").read_bytes() == b"" and out.stat().st_size == expected["stdout_bytes"]
            and sha(out) == expected["stdout_sha256"], "CLI output differs")


def limit_as():
    resource.setrlimit(resource.RLIMIT_AS, (16 * MiB, 16 * MiB))


def trial(arm, exe, folder, want, helper, kind):
    quiet(folder)
    pipe = arm == "d14_pipe"
    cmd = [exe, "-" if pipe else NAME]
    result = {}
    if kind == "time":
        with feed(pipe, helper, folder, result) as stdin:
            sp.run([folder / "meter", "metric", "out", "err", "90", "--", *cmd],
                   stdin=stdin, cwd=folder, check=True, timeout=100)
        data = json.loads((folder / "metric").read_bytes())
        usage = data["rusage"]
        require(not data["timed_out"] and data["exit_code"] == 0, "CLI timed out")
        result.update(ms=round(1000 * data["elapsed_seconds"], 6),
                      cpu_ms=round(1000 * (usage["system_seconds"] + usage["user_seconds"]), 6),
                      peak_kib=usage["maxrss_kib"], major_faults=usage["major_faults"],
                      voluntary=usage["voluntary_context_switches"], involuntary=usage["involuntary_context_switches"])
    else:
        with (folder / "out").open("wb") as stdout, (folder / "err").open("wb") as stderr, \
                tempfile.TemporaryFile(dir=folder) as side:
            options = {}
            if kind == "calls":
                options = dict(pass_fds=(side.fileno(),),
                               env={**os.environ, "LD_PRELOAD": str(folder / "path_calls.so"),
                                    "YV_D14_SIDE_FD": str(side.fileno())})
            elif kind == "limit":
                options = dict(preexec_fn=limit_as)
                result["rlimit_as"] = 16 * MiB
            with feed(pipe, helper, folder, result) as stdin:
                with sp.Popen(cmd, cwd=folder, stdin=stdin, stdout=stdout, stderr=stderr, **options) as app:
                    proc = kernel_wait(app)
            if kind == "calls":
                side.seek(0)
                result["matched"] = c = json.load(side)
                chunks = want["bytes"] // 65536
                old = arm == "d13_file"
                opens = chunks + 1 if old else int(not pipe)
                require(c["open"] == c["close"] == opens and not c["overlaps"] and not c["outstanding"]
                        and c["lseek"] == (chunks if old else 0) and c["pread"] == 0
                        and c["read_bytes"] == want["bytes"] and c["eof"] == 1
                        and 0 < c["max_request"] <= 65536 and c["write_bytes"] == want["stdout_bytes"],
                        f"{arm} interposition control failed: {c}")
            elif kind == "proc":
                require(proc["rchar"] >= want["bytes"] and proc["wchar"] == want["stdout_bytes"]
                        and proc["syscr"] > 0 and proc["syscw"] > 0, f"bad proc control: {proc}")
                result["consumer_proc"] = proc
    if pipe:
        require(result["producer_proc"]["wchar"] == want["bytes"], "producer byte drift")
    verify(folder, want)
    return result


def summarize(samples, size):
    out = {}
    for key in ("ms", "cpu_ms", "peak_kib"):
        vals = [s[key] for s in samples]
        p50 = median(vals)
        out[key] = dict(p50=round(p50, 6), mad=round(median(abs(v-p50) for v in vals), 6),
                        low=min(vals), high=max(vals))
    out["input_mib_s"] = round(size / MiB * 1000 / out["ms"]["p50"], 3)
    return out


def run(args, folder):
    require(sha(GOLDEN) == LOCK, "D13 truth changed")
    expected = json.loads(GOLDEN.read_bytes())
    exes = dict(zip(ARMS, (args.old.resolve(), args.new.resolve(), args.new.resolve())))
    require(sha(exes["d13_file"].with_suffix(".c")) == OLD_C, "D13 emission changed")
    require(sha(exes["d13_file"]) == OLD_RELEASE, "D13 Release changed")
    quiet(folder)
    build_tools(folder)
    order = list(itertools.permutations(ARMS))
    data = dict(schema="yv-d14-stream/1", kernel=platform.release(), arch=platform.machine(),
                cpu_label=next(x.split(":", 1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines()
                               if x.startswith("model name")), cpu=args.cpu, producer_cpu=args.helper,
                generator=sha(D13 / "fixtures.py"), golden=LOCK, base_meter=sha(METER),
                runner=sha(Path(__file__)), counter_source=sha(HERE / "path_calls.c"),
                tools={n: sha(folder / n) for n in ("meter", "meter.c", "path_calls.so")},
                cat=sha(CAT), warmups=1, retained=len(order), order=order, cases={},
                binaries={arm: dict(release=sha(p), emission=sha(p.with_suffix(".c"))) for arm, p in exes.items()})
    for name in ("1MiB", "8MiB", "64MiB"):
        print("D14:", name, file=sys.stderr, flush=True)
        fixture = folder / NAME
        want = freeze(name, fixture)
        require(want == expected[name], f"oracle changed: {name}")
        stamp = fixture.stat()
        row = data["cases"][name] = dict(oracle=want, load_start=os.getloadavg(),
                                         arms={k: dict(samples=[]) for k in ARMS})
        for i, seq in enumerate([ARMS, *order]):
            for arm in seq:
                result = trial(arm, exes[arm], folder, want, args.helper, "time")
                if i:
                    row["arms"][arm]["samples"].append(result)
        row["load_end"] = os.getloadavg()
        for arm, obs in row["arms"].items():
            obs["summary"] = summarize(obs["samples"], want["bytes"])
            for kind in (["proc", "calls", "limit"] if name == "64MiB" else ["proc", "calls"]):
                obs[kind] = trial(arm, exes[arm], folder, want, args.helper, kind)
        now = fixture.stat()
        require(now.st_ino == stamp.st_ino and now.st_mtime_ns == stamp.st_mtime_ns
                and sha(fixture) == want["input_sha256"], "input changed during trial")
        fixture.unlink()  # Generated by freeze(..., 'xb') in our private scratch directory.
    require(all(sha(p) == data["binaries"][arm]["release"] for arm, p in exes.items()), "CLI changed")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("scratch", "old", "new"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--helper", type=int, required=True)
    args = parser.parse_args()
    require({args.cpu, args.helper} <= os.sched_getaffinity(0) and args.cpu != args.helper, "choose two CPUs")
    require(not os.getenv("LD_PRELOAD"), "remove external interposition first")
    os.sched_setaffinity(0, {args.cpu})
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(), prefix="yv-d14-") as work:
        print(json.dumps(run(args, Path(work)), indent=2))

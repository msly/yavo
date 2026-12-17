"""D39: real ndjson-to-csv, two independent 8 MiB keys-only variations.

Run from the checkout root. First run --counts CC36 CC39 --zig "$ZIG"
(reuses D9's private allocation probe); separately run --time CLI36 CLI39
at idle. Both require --work PATH on a disk with sufficient headroom.
Only CLI outputs from uninstrumented Zig Release binaries are timed.
"""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess as sp
import sys
import tempfile

ARMS = ("D36", "D39")
BASE = "d73075351abdb4cd500ebe57f31b8d8beab7f2f9"
APP = "examples/ndjson-to-csv/main.yv"
RT = "compiler/runtime/yavo_rt.h"
FIELDS = ["id", "level", "msg", "missing"]
REPS = 16384


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def reserve(work):
    for location, extra in ((work, 64 * 1024**2), ("/tmp", 0)):
        s = os.statvfs(location)
        require(s.f_bavail*s.f_frsize >= 3_005_000_000 + extra and
                s.f_favail >= 150_160, f"insufficient reserve: {location}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(path):
    return sp.check_output(["git", "show", f"{BASE}:{path}"])


def fixtures(folder):
    # Same row count, byte count, values and output. Only keys and trailing
    # JSON whitespace vary. Repeated root key intentionally uses last-wins.
    cases = {}
    for kind in ("plain", "escaped"):
        lines = [
            '{"id":1,"level":"INFO","msg":"hello, world","ignored":[false,null,{}]}',
            '{"id":2,"msg":"雪\\nline with \\"quotes\\"","level":"WARN","other":true}',
            '{"id":3,"level":"ERROR","ignored":{"msg":"not selected"}}',
            '{"id":-1,"level":"INFO","msg":"last","id":4}',
        ]
        block = bytearray()
        out = io.StringIO(newline="")
        writer = csv.writer(out, lineterminator="\n")
        for line in lines:
            if kind == "escaped":
                for key in (*FIELDS, "ignored", "other"):
                    line = line.replace(f'"{key}":', f'"\\u{ord(key[0]):04x}{key[1:]}":')
            raw = line.encode().ljust(127) + b"\n"
            require(len(raw) == 128, "line overflow")
            block.extend(raw)
            obj = json.loads(raw)
            writer.writerow([obj.get(field, "") for field in FIELDS])
        data = bytes(block) * REPS
        expected = (",".join(FIELDS)+"\n").encode() + out.getvalue().encode() * REPS
        (folder/kind).write_bytes(data)
        cases[kind] = dict(bytes=len(data), rows=4*REPS, stdin=digest(data),
                           args=["--fields", ",".join(FIELDS), "-"], exit=0,
                           stdout=digest(expected), stdout_bytes=len(expected), stderr="")
    require(cases["plain"]["stdout"] == cases["escaped"]["stdout"], "oracle disagrees")
    require(cases["plain"]["stdin"] != cases["escaped"]["stdin"], "identical fixtures")
    return cases


def census(a, work, cases):
    # Use the original D9 count.py unchanged, including its malformed
    # unselected-value control and escaped-key duplicate/skip control.
    for name in ("count.py", "counter.h"):
        (work/name).write_bytes(git("experiments/yv-d9-ndjson/alloc/"+name))
    truth = work/"golden.json"
    truth.write_text(json.dumps({"scales":cases}, sort_keys=True))
    result = {}
    for arm, compiler in zip(ARMS, a.counts):
        reserve(work)
        command = [sys.executable, "-B", work/"count.py", "--root", Path.cwd(),
                   "--yavo", compiler, "--zig", a.zig, "--inputs", work, "--golden", truth]
        result[arm] = json.loads(sp.check_output(command, env=dict(os.environ, TMPDIR=str(work))))
    keys = ("calls", "fresh", "resize", "free_nonnull", "requested")
    result["delta"] = {k: {f:result["D39"]["scales"][k][f]-result["D36"]["scales"][k][f]
                           for f in keys} for k in cases}
    return result


def stats(values):
    m = median(values)
    return dict(median=m, mad=median(abs(x-m) for x in values), min=min(values), max=max(values))


def summarize(rows):
    result = {}
    for field in ("wall_us", "cpu_us", "rss_kib"):
        old, new = ([row[arm][field] for row in rows] for arm in ARMS)
        deltas = [b-a for a, b in zip(old,new)]
        require(min(old+new) > 0, f"missing {field}")
        result[field] = dict(D36=stats(old), D39=stats(new),
                             paired_delta=stats(deltas),
                             paired_pct=stats([100*d/a for d,a in zip(deltas,old)]),
                             median_pct=100*(median(new)/median(old)-1),
                             slower_or_larger=sum(d>0 for d in deltas))
    for field in ("wall_us", "cpu_us"):
        r = result[field]
        r["clear_slowdown"] = (r["paired_pct"]["median"] > 5 and
                               r["paired_delta"]["median"] > 200 and
                               r["slower_or_larger"] >= 0.75*len(rows))
    return result


def timing(a, work, cases):
    (work/"perf_support.py").write_bytes(git("tools/ci/perf_support.py"))
    sys.path.insert(0, str(work))
    import perf_support as perf

    def quiet():
        require(not perf.foreign_builds(perf.proc_table()), "concurrent build detected")

    require(not os.environ.get("LD_PRELOAD"), "remove instrumentation")
    quiet()
    source = git("tools/ci/perf_wait4.c")
    needle = b'open("/dev/null", O_RDONLY)'
    require(source.count(needle)==1, "unexpected wait4 observer")
    observer = source.replace(needle, b"dup(STDIN_FILENO)")
    sp.run(["cc", "-std=c17", "-O2", "-x", "c", "-", "-o", work/"meter"],
           check=True, input=observer, env=dict(os.environ, TMPDIR=str(work)))
    os.sched_setaffinity(0, {a.cpu})
    require(os.sched_getaffinity(0) == {a.cpu}, "pinning failed")
    binaries = dict(zip(ARMS, [p.resolve(strict=True) for p in a.time]))
    hashes = {k:perf.digest(p) for k,p in binaries.items()}
    results = dict(cpu=a.cpu, model=platform.machine(), kernel=platform.release(),
                   meter_sha256=digest(observer), binaries=hashes, trials={})
    for index, (kind, case) in enumerate(cases.items()):
        path = work/kind
        require(perf.digest(path)==case["stdin"], "input drift")
        trial = results["trials"][kind] = dict(load_start=os.getloadavg(), warmup=[], raw=[])
        for i in range(-2, a.pairs):
            reserve(work)
            quiet()
            order = ARMS if (index+i)%2==0 else ARMS[::-1]
            row = dict(pair=i, order=order)
            for arm in order:
                alias = work/"ndjson-to-csv"
                alias.symlink_to(binaries[arm])
                try:
                    with path.open("rb") as src:
                        cmd = ["./meter", "stat", "output", "err", "60", "--",
                               "./ndjson-to-csv", *case["args"]]
                        p = sp.run(cmd, stdin=src, cwd=work, timeout=65)
                finally:
                    alias.unlink()
                reading = json.loads((work/"stat").read_text())
                sha = perf.digest(work/"output")
                require(not reading["timed_out"] and p.returncode==reading["exit_code"]==case["exit"]
                        and (work/"err").read_bytes()==case["stderr"].encode()
                        and (work/"output").stat().st_size==case["stdout_bytes"]
                        and sha==case["stdout"], f"{kind} {arm} output mismatch")
                usage = reading["rusage"]
                row[arm] = dict(wall_us=round(1e6*reading["elapsed_seconds"], 3),
                                cpu_us=round(1e6*(usage["user_seconds"]+usage["system_seconds"])),
                                system_us=round(1e6*usage["system_seconds"]), rss_kib=usage["maxrss_kib"],
                                involuntary=usage["involuntary_context_switches"],
                                major_faults=usage["major_faults"], stdout=sha, exit=p.returncode)
            trial["warmup" if i<0 else "raw"].append(row)
            quiet()
        trial["summary"] = summarize(trial["raw"])
        trial["load_end"] = os.getloadavg()
        require(perf.digest(path)==case["stdin"], "input drift after timing")
    require(hashes=={k:perf.digest(p) for k,p in binaries.items()}, "binary drift")
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", required=True, type=Path)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--time", nargs=2, type=Path, metavar=("CLI36", "CLI39"))
    g.add_argument("--counts", nargs=2, type=Path, metavar=("CC36", "CC39"))
    p.add_argument("--zig", type=Path)
    p.add_argument("--pairs", type=int, default=24)
    p.add_argument("--cpu", type=int, default=max(os.sched_getaffinity(0)))
    a = p.parse_args()
    require(not a.counts or a.zig, "--counts requires --zig")
    require(a.pairs>=12 and a.pairs%2==0, "use an even number >=12")
    reserve(a.work)
    for name in (APP, RT):
        require(Path(name).read_bytes()==git(name), f"{name} differs from D36")
    with tempfile.TemporaryDirectory(dir=a.work.resolve(strict=True)) as tmp:
        work = Path(tmp)
        cases = fixtures(work)
        report = dict(schema="yv-d39-ndjson/1", base=BASE, app=digest(git(APP)),
                      runtime=digest(git(RT)), harness=digest(Path(__file__).read_bytes()), cases=cases)
        if a.counts:
            report["allocations"] = census(a, work, cases)
        else:
            report["timing"] = timing(a, work, cases)
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

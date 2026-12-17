"""Local Linux observations, not a CI performance gate or part of yavo fmt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT / "tools/ci"
sys.path.insert(0, str(TOOLS))
import perf_support as perf

METER = TOOLS / "perf_wait4.c"
WARMUPS, REPEATS = 2, 7
REAL = {
    "std/json.yv": "97ee48418b8dc3b87eb4030e50966a8fb2cf795b505fc561443a2630e04e9c24",
    "selfhost/codegen.yv": "343c91f64be9b9f3f42859476c4baa85cb8a7b1188079ebfc119a734b6f58a55",
}


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def generated(n):
    # Same density at both sizes: independently checkable statements, not a padded comment.
    program = bytearray(b"fn main() {\n")
    for i in range(n):
        key = f'line {i:05}: //雪 {{ }} \\"\\t'
        line = f'    assert("{key}" == "{key}" && {i} + 7 == {i + 7}) // probe {i:05}'.encode()
        require(len(line) <= 127, "fixture row exceeds 128 bytes")
        program += line.ljust(127, b".") + b"\n"
    return bytes(program) + b"}\n"


def inputs():
    for name, sha in REAL.items():
        require(perf.digest(ROOT / name) == sha, f"not the frozen D10 input: {name}")
        yield name, (ROOT / name).read_bytes()
    for n in (1024, 8192):
        yield f"generated-{n}", generated(n)


def guard(folder):
    require(shutil.disk_usage(folder).free >= (3 << 30) + (32 << 20), "3 GiB reserve at risk")
    require(not perf.foreign_builds(perf.proc_table()), "another build detected; retry when idle")


def invoke(binary, tmp, *args, code=0):
    proc = subprocess.run([binary, *args], cwd=tmp, timeout=30, capture_output=True)
    require(proc.returncode == code and bool(proc.stderr) == (code == 1),
            f"{args}: exit {proc.returncode}, stderr {proc.stderr[:300]!r}")
    return proc.stdout


def prepare(binary, baseline, tmp, name, data):
    raw, clean, changed, bad = ("original.yv", "clean.yv", "changed.yv", "broken.yv")
    (tmp / raw).write_bytes(data)
    expected = invoke(binary, tmp, "fmt", raw)
    require(expected, "empty output")
    (tmp / clean).write_bytes(expected)
    require(invoke(binary, tmp, "fmt", clean) == expected, "not idempotent")
    if name not in REAL:
        for src in (raw, clean):
            require(not invoke(baseline, tmp, "check", src), "D10 check emitted unexpected text")
    # Alter indentation at the first code line, not the contents of an initial comment.
    lines = expected.splitlines(keepends=True)
    pos = next(i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith(b"//"))
    lines[pos] = b"  \t" + lines[pos]
    (tmp / changed).write_bytes(b"".join(lines))
    require(invoke(binary, tmp, "fmt", changed) == expected, "indentation change not normalized")
    (tmp / bad).write_bytes(data + b"\nfn broken( {\n")
    require(not invoke(binary, tmp, "fmt", bad, code=1), "partial stdout on parse failure")
    return {
        "stdout": (["fmt", raw], 0, expected),
        "clean": (["fmt", "--check", clean], 0, b""),
        "different": (["fmt", "--check", changed], 3, (changed + "\n").encode()),
        "syntax_error": (["fmt", "--check", bad], 1, b""),
    }


def sample(binary, tmp, case):
    argv, code, expected = case
    proc = subprocess.run([tmp / "meter", "usage", "out", "err", "30", "--", binary, *argv],
                          cwd=tmp, timeout=35, check=False)
    usage = json.loads((tmp / "usage").read_bytes())
    err = (tmp / "err").read_bytes()
    require(proc.returncode == usage["exit_code"] == code and not usage["timed_out"]
            and not usage["signal"] and bool(err) == (code == 1)
            and (tmp / "out").read_bytes() == expected, f"{argv}: exit {proc.returncode}, {err[:300]!r}")
    return [round(usage["elapsed_seconds"] * 1000, 6), usage["rusage"]["maxrss_kib"]]


def details(path):
    stat = path.stat()
    return stat.st_size, perf.digest(path), stat.st_mtime_ns, stat.st_ino


def measure(binary, baseline, tmp, name, data):
    cases = prepare(binary, baseline, tmp, name, data)
    files = {spec[0][-1]: details(tmp / spec[0][-1]) for spec in cases.values()}
    require(files["original.yv"][1] == hashlib.sha256(data).hexdigest(), "input changed")
    rows = {k: [] for k in cases}
    order = list(cases)
    for i in range(WARMUPS + REPEATS):
        guard(tmp)
        for k in order:
            row = sample(binary, tmp, cases[k])
            if i >= WARMUPS:
                rows[k].append(row)
        order.append(order.pop(0))
    result = {}
    for k, samples in rows.items():
        argv, code, _ = cases[k]
        source = files[argv[-1]]
        require(details(tmp / argv[-1]) == source, "input modified")
        elapsed, rss = zip(*samples)
        center = median(elapsed)
        result[k] = {"argv": argv, "exit": code, "bytes": source[0], "sha256": source[1],
                     "median_ms": center, "min_ms": min(elapsed), "max_ms": max(elapsed),
                     "mad_ms": round(median(abs(t - center) for t in elapsed), 6),
                     "median_kib": median(rss), "peak_kib": max(rss), "samples": samples}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yavo", required=True, type=Path, help="candidate native binary")
    parser.add_argument("--baseline", required=True, type=Path, help="D10 for generated input checks")
    parser.add_argument("--cpu", type=int, help="pin all invocations to one allowed Linux logical CPU")
    args = parser.parse_args()
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    binary, baseline = args.yavo.resolve(), args.baseline.resolve()
    with tempfile.TemporaryDirectory(prefix="d11fmt-") as temp:
        tmp = Path(temp)
        guard(tmp)
        subprocess.run(["cc", "-O2", "-std=c17", METER, "-o", tmp / "meter"], check=True)
        result = {"schema": "yv-d11-fmt-linux/1", "kernel": platform.release(), "arch": platform.machine(),
                  "cpus": sorted(os.sched_getaffinity(0)), "load_start": os.getloadavg(),
                  "yavo": perf.digest(binary), "baseline": perf.digest(baseline),
                  "harness": perf.digest(__file__), "meter_source": perf.digest(METER),
                  "meter": perf.digest(tmp / "meter"), "warmups": WARMUPS, "repeats": REPEATS,
                  "sample_fields": ["wall_ms", "wait4_peak_kib"], "cases": {}}
        for name, data in inputs():
            guard(tmp)
            result["cases"][name] = measure(binary, baseline, tmp, name, data)
        guard(tmp)
        require(result["yavo"] == perf.digest(binary) and result["baseline"] == perf.digest(baseline),
                "compiler changed")
        result["load_end"] = os.getloadavg()
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

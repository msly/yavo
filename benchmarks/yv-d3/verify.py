"""Linux search acceptance; paired Release runs use the existing native wait4 meter."""
import argparse
from hashlib import sha256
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "benchmarks/yv-d1"))
import run as d1  # Reuse the D1 build observer, paired statistics and noise rules.

digest, require = d1.perf.digest, d1.require
GOLDEN = HERE / "golden.json"
PIN = "c7a0ec46f46e3652582a96844eca52fb5d096807de7e12fab81a0d2afcf0fd75"
JOBS = dict(zip(d1.ARMS, (1, 4), strict=True))


def compare(name, code, out, err, expected):
    if (code != expected["exit"] or err != expected["stderr"].encode()
            or len(out) != expected["stdout_bytes"] or sha256(out).hexdigest() != expected["stdout"]):
        raise RuntimeError(f"{name}: exit {code}, stderr {err[:160]!r}, stdout {len(out)} B "
                           f"{sha256(out).hexdigest()} {out[:80]!r}")


def interrupted(command, options, sink):
    with subprocess.Popen(command, stdout=subprocess.PIPE, **options) as p:
        try:
            if sink == "delay":
                time.sleep(.15)
                require(p.poll() is None, "stdout did not backpressure producer")
                out, err = p.communicate(timeout=30)
            else:
                out = b""
                while len(out) < 4096:
                    require(select.select([p.stdout], [], [], 10)[0], "no progress before pipe close")
                    part = os.read(p.stdout.fileno(), 4096 - len(out))
                    require(part, "truncated prefix before pipe close")
                    out += part
                p.stdout.close()
                _, err = p.communicate(timeout=30)
            return p.returncode, out, err
        finally:
            if p.poll() is None:
                p.kill()


def run(binary, folder, case, jobs):
    command = [binary, *(["--jobs", str(jobs)] if jobs else []), *case["args"]]
    options = dict(cwd=folder, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, env=d1.environment())
    sink = case.get("sink", "pipe")
    if sink in ("partial", "delay"):
        return interrupted(command, options, sink)
    target = subprocess.PIPE
    if sink == "full":
        target = os.open("/dev/full", os.O_WRONLY)
    elif sink == "epipe":
        r, target = os.pipe()
        os.close(r)
    try:
        result = subprocess.run(command, stdout=target, timeout=30, **options)
        return result.returncode, result.stdout or b"", result.stderr
    finally:
        if target != subprocess.PIPE:
            os.close(target)


def check(exe, folder, golden, limited):
    require(os.geteuid() != 0, "run as non-root for definitive permission errors")
    require(fx.checks(folder) == golden["checks"], "changed acceptance oracle")
    for name in ("locked", "denied"):
        require(not os.access(folder / name, os.R_OK), "cannot induce EACCES")
    tests = [(name, case, jobs) for name, case in golden["checks"].items()
             for jobs in (case["jobs"] or [None])]
    for name, spec in golden["workloads"].items():
        require(fx.describe(name, folder) == spec, f"changed {name} oracle")
        verify_inputs(folder, name, spec)
        tests += [(f"{name}-{mode}", spec[mode], jobs)
                  for mode in ("rows", "count") for jobs in JOBS.values()]
    passed, failures = [], []
    for name, case, jobs in tests:
        label = f"{name}:{jobs or 'default'}"
        try:
            compare(label, *run(exe, folder, case, jobs), case)
            passed.append(label)
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            failures.append(f"{label}: {error}")
    require(not failures, f"{len(passed)}/{len(tests)} passed\n" + "\n".join(failures))
    if limited:
        # Use a smaller initial RLIMIT_STACK so default pthread stacks fit.
        # Only the small-record scale cases, never ASan or 8 MiB edge rows.
        for name, spec in golden["workloads"].items():
            for jobs in JOBS.values():
                case = spec["rows"]
                cmd = ["prlimit", "--as=25165824:25165824", "--stack=2097152:2097152",
                       "--nofile=32:32", "--", exe, "-j", str(jobs), *case["args"]]
                p = subprocess.run(cmd, cwd=folder, env=d1.environment(), stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=30)
                label = f"limited-{name}:{jobs}"
                compare(label, p.returncode, p.stdout, p.stderr, case)
                passed.append(label)
    return {"passed": passed}


def verify_inputs(folder, name, spec):
    root = folder / name
    paths = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
    tree = sha256()
    require(len(paths) == spec["files"], f"file count changed: {name}")
    for p in paths:
        require(not p.is_symlink(), "unexpected symlink")
        tree.update(f"{p.relative_to(folder)}\0{p.stat().st_size}\0{digest(p)}\n".encode())
    require(tree.hexdigest() == spec["tree_sha256"], f"input changed: {name}")


def trial(exe, meter, folder, case, arm):
    usage, output, errors = (folder / n for n in ("usage", "out", "err"))
    usage.unlink(missing_ok=True)
    cmd = [meter, usage, output, errors, "60", "--", exe, "--jobs", str(JOBS[arm]), *case["args"]]
    busy = set(d1.foreign())
    load = os.getloadavg()
    ticks = d1.cpu_ticks()
    start = time.monotonic()
    with subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL, env=d1.environment()) as p:
        while True:
            try:
                p.wait(timeout=.05)
                break
            except subprocess.TimeoutExpired:
                busy.update(d1.foreign())
    elapsed = time.monotonic() - start
    ticks = d1.cpu_ticks() - ticks
    busy.update(d1.foreign())
    result = json.loads(usage.read_bytes())
    require(result["exit_code"] == p.returncode and not result["timed_out"]
            and not result["signal"], "meter or program failed")
    compare(arm, p.returncode, output.read_bytes(), errors.read_bytes(), case)
    ru = result["rusage"]
    # Same observer tolerance as D1. Wall and peak RSS are the C meter's
    # child measurements, not Python's sampling interval or high water mark.
    extra = (ticks - 2) / os.sysconf("SC_CLK_TCK") - ru["user_seconds"] - ru["system_seconds"]
    return dict(arm=arm, jobs=JOBS[arm], ms=result["elapsed_seconds"]*1000,
                rss_kib=ru["maxrss_kib"], user_s=ru["user_seconds"], system_s=ru["system_seconds"],
                loadavg=load, other_busy_cores=round(max(0, extra / elapsed), 3),
                foreign_builds=sorted(busy), supervisor_bytes=result["supervisor_rss_before_fork_bytes"],
                stdout=case["stdout"], exit=p.returncode)


def bench(exe, folder, golden, meter):
    require(meter and meter.is_file(), "provide a compiled tools/ci/perf_wait4.c via --meter")
    require(not d1.foreign(), "other build detected; defer sampling")
    report = dict(meter=digest(meter), allowed_cpus=sorted(os.sched_getaffinity(0)),
                  cpu=d1.perf.host_record()["cpu_model"], kernel=platform.release(), arms=JOBS,
                  started_ns=time.time_ns(), workloads={})
    for name, spec in golden["workloads"].items():
        require(fx.describe(name, folder) == spec, f"changed {name} oracle")
        verify_inputs(folder, name, spec)
        data = report["workloads"][name] = dict(warmups=[], pairs=[])
        for group, n in (("warmups", 2), ("pairs", 6)):
            for i in range(n):
                order = d1.ARMS[::1 if i % 2 == 0 else -1]
                pair = [trial(exe, meter, folder, spec["rows"], arm) for arm in order]
                data[group].append(pair)
        verify_inputs(folder, name, spec)
        data["summary"] = d1.summary(data["pairs"])
        print(name, json.dumps(data["summary"]), flush=True)
    require(digest(meter) == report["meter"], "meter changed during sampling")
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["check", "bench"])
    ap.add_argument("binary", type=Path)
    ap.add_argument("--meter", type=Path)
    ap.add_argument("--limited", action="store_true", help="add Release resource-cap checks")
    ap.add_argument("-o", "--output", type=Path)
    args = ap.parse_args()
    require(not args.limited or args.mode == "check", "--limited applies only to check")
    if args.output:
        require(not args.output.exists(), "refuse to overwrite a report")
        require(args.output.parent.is_dir(), "missing output directory")
    require(digest(GOLDEN) == PIN, "changed golden.json")
    golden = json.loads(GOLDEN.read_bytes())
    exe = args.binary.resolve()
    report = dict(binary=digest(exe), size=exe.stat().st_size, mode=args.mode, golden=PIN,
                  fixtures=digest(HERE / "fixtures.py"), verifier=digest(Path(__file__)),
                  observer=d1.bindings())
    location = ROOT / "build/yv-d3"
    location.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=location) as tmp:
        if args.mode == "check":
            report.update(check(exe, Path(tmp), golden, args.limited))
            print(f'{len(report["passed"])} exact CLI checks passed')
        else:
            report.update(bench(exe, Path(tmp), golden, args.meter and args.meter.resolve()))
    require(digest(exe) == report["binary"], "changed executable")
    if args.output:
        with args.output.open("x") as f:
            json.dump(report, f, sort_keys=True, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()

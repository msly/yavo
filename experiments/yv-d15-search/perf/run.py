"""YV-D15: Linux/glibc paired native yv-search benchmark (no compiler invoked)."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import runpy
import shutil
from statistics import median
import subprocess as sp
import sys
import tempfile
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
D3 = ROOT / "benchmarks/yv-d3"
D4 = ROOT / "benchmarks/yv-d4-search/stress-golden.json"
D14 = ROOT / "experiments/yv-d14-stream/perf/run.py"
METER = ROOT / "tools/ci/perf_wait4.c"
D3_PIN = "c7a0ec46f46e3652582a96844eca52fb5d096807de7e12fab81a0d2afcf0fd75"
D4_PIN = "ebb12b1ae4aad254987129535cd80e353ce769db93e1240ed6da67eb8131447c"
BURST_TREE = "dfb9c74fc714580ac4d15dc631d4ad91aa1c03464ba9611db4059da2b5803901"
# Reuse D14's waited-child /proc accounting and D3's independent UTF-8 oracle.
d14 = SimpleNamespace(**runpy.run_path(str(D14)))
fx = SimpleNamespace(**runpy.run_path(str(D3 / "fixtures.py")))
require, perf, digest = d14.require, d14.perf_support, d14.sha
ARMS = ("old", "new")
SHAPES = ("large.log", "tree", "burst")
VARIANTS = [(mode, j) for mode in ("rows", "count") for j in (1, 4)]
PAIRS = 8


def guard(path, upcoming=0):
    require(shutil.disk_usage(path).free >= (3 << 30) + (96 << 20), "disk safety margin")
    require(os.statvfs(path).f_favail >= 150_000 + upcoming, "inode safety margin")


def inputs(folder, shape):
    if shape != "burst":
        wanted = json.loads((D3 / "golden.json").read_bytes())["workloads"][shape]
        require(fx.describe(shape, folder) == wanted, "D3 oracle changed")
        return wanted
    # Only D4's dense subset. Do not create any permission/invalid fixtures.
    files = [(f"burst/{i:03}", (f"hit {i:03} ".encode().ljust(255, b"x") + b"\n") * 128)
             for i in range(67)]
    for path, data in reversed(files):
        fx.save(folder, path, data)
    expected = json.loads(D4.read_bytes())
    rows, counts = fx.oracle(files, "hit")
    require(fx.output(["hit", "burst"], rows) == expected["dense"] and
            fx.output(["-c", "hit", "burst"], counts) == expected["dense-count"], "D4 oracle changed")
    return dict(rows=expected["dense"], count=expected["dense-count"], files=len(files),
                matches=rows.count(b"\n"), bytes=sum(len(b) for _, b in files), tree_sha256=BURST_TREE,
                bytes_sha256=sha256(b"".join(b for _, b in files)).hexdigest())


def inspect(folder, shape, spec):
    root = folder / shape
    paths = [root] if root.is_file() else sorted(p for p in root.rglob("*") if not p.is_dir())
    require(len(paths) == spec["files"], "wrong file count")
    tree = sha256()
    for p in paths:
        require(not p.is_symlink() and p.is_file(), "unexpected input")
        tree.update(f"{p.relative_to(folder)}\0{p.stat().st_size}\0{digest(p)}\n".encode())
    require(tree.hexdigest() == spec["tree_sha256"], "wrong corpus")


def verify(folder, case):
    out = folder / "out"
    require((folder / "err").read_bytes() == case["stderr"].encode() and
            out.stat().st_size == case["stdout_bytes"] and digest(out) == case["stdout"],
            f'output drift: {case["args"]}')


def background():
    return sorted({b["comm"] for b in perf.foreign_builds(perf.proc_table())})


def ticks():
    fields = Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    return sum(int(fields[i]) for i in (0, 1, 2, 5, 6, 7))


def timed(cmd, folder, case):
    guard(folder)
    require(not background(), "concurrent build before timing")
    before, start = ticks(), time.monotonic()
    sp.run([folder / "meter", "metric", "out", "err", "90", "--", *cmd], cwd=folder,
           check=True, stdin=sp.DEVNULL, timeout=95)
    span, busy = time.monotonic() - start, ticks() - before
    require(not background(), "concurrent build after timing")
    row = json.loads((folder / "metric").read_bytes())
    require(not row["timed_out"] and row["exit_code"] == case["exit"] == 0, "CLI failure")
    verify(folder, case)
    u = row["rusage"]
    cpu = u["user_seconds"] + u["system_seconds"]
    # D1 estimate: deduct the measured child CPU and two ticks for quantization.
    extra = max(0, (busy - 2) / os.sysconf("SC_CLK_TCK") - cpu)
    return dict(ms=round(row["elapsed_seconds"] * 1000, 6), rss_kib=u["maxrss_kib"],
                user_s=u["user_seconds"], system_s=u["system_seconds"], major=u["major_faults"],
                voluntary=u["voluntary_context_switches"], involuntary=u["involuntary_context_switches"],
                other_busy_cores=round(extra / span, 3), exit=row["exit_code"])


def profile(cmd, folder, case, spec, old, jobs):
    result = {}
    for preload in (False, True):
        with (folder / "out").open("wb") as out, (folder / "err").open("wb") as err, \
                tempfile.TemporaryFile(dir=folder) as side:
            opts = {}
            if preload:
                opts = dict(pass_fds=(side.fileno(),), env={**os.environ,
                            "LD_PRELOAD": str(folder / "path_calls.so"), "YV_D15_SIDE_FD": str(side.fileno())})
            with sp.Popen(cmd, cwd=folder, stdin=sp.DEVNULL, stdout=out, stderr=err, **opts) as app:
                proc = d14.kernel_wait(app)
            verify(folder, case)
            if not preload:
                require(proc["rchar"] >= spec["bytes"] and proc["wchar"] == case["stdout_bytes"] and
                        proc["syscr"] > 0 and proc["syscw"] > 0, f"kernel counters: {proc}")
                result["proc"] = proc
                continue
            side.seek(0)
            c = result["calls"] = json.load(side)
            # Fixtures have equal-sized files and do not split Unicode scalars at 64 KiB.
            files = spec["files"]
            chunks = (spec["bytes"] // files + 65535) // 65536
            opens = 1 + (chunks if old else 0)
            require(c["open"] == c["close"] == c["fstat"] == files * opens and
                    c["unique"] == files and c["max_opens_per_file"] == opens and
                    c["lseek"] == files * (opens - 1) and c["outstanding"] == 0 and
                    1 <= c["peak_active"] <= jobs and c["eof"] >= files and
                    c["read_bytes"] == spec["bytes"] and c["write_bytes"] == case["stdout_bytes"],
                    f"input accounting: {cmd} {c}")
    return result


def stats(values):
    mid = median(values)
    return dict(p50=round(mid, 6), mad=round(median(abs(x-mid) for x in values), 6),
                low=min(values), high=max(values))


def summary(pairs):
    require(len(pairs) == PAIRS, "incomplete matrix")
    result, flags = {}, []
    for arm in ARMS:
        result[arm] = {k: stats([p[arm][k] for p in pairs]) for k in ("ms", "rss_kib")}
        wall = result[arm]["ms"]
        if wall["mad"] > .10 * wall["p50"]:
            flags.append(arm + ": MAD > 10%")
        if result[arm]["rss_kib"]["low"] <= 0:
            flags.append(arm + ": RSS unavailable")
        if any(p[arm]["other_busy_cores"] > .5 for p in pairs):
            flags.append(arm + ": background CPU/steal estimate > 0.5 cores")
    deltas = [round(100 * (p["new"]["ms"] / p["old"]["ms"] - 1), 4) for p in pairs]
    delta = 100 * (result["new"]["ms"]["p50"] / result["old"]["ms"]["p50"] - 1)
    result.update(paired_delta_pct=stats(deltas), p50_delta_pct=round(delta, 4),
                  new_faster=sum(x < 0 for x in deltas), over_5pct_regression=delta > 5, noise=flags)
    return result


def run(args, folder):
    guard(folder)
    require(digest(D3 / "golden.json") == D3_PIN and digest(D4) == D4_PIN, "frozen manifests changed")
    exes = {k: getattr(args, k).resolve() for k in ARMS}
    identities = {k: dict(release=digest(p), emission=digest(p.with_suffix(".c"))) for k, p in exes.items()}
    require(identities["old"]["release"] != identities["new"]["release"], "same executable")
    sp.run(["cc", "-std=c17", "-O2", METER, "-o", "meter"], cwd=folder, check=True)
    sp.run(["cc", "-std=gnu17", "-O2", "-Wall", "-Werror", "-fPIC", "-shared",
            HERE / "path_calls.c", "-pthread", "-ldl", "-o", "path_calls.so"], cwd=folder, check=True)
    cpus = args.cpus
    data = dict(schema="yv-d15-search/1", arch=platform.machine(), kernel=platform.release(),
                model=next(x.split(":", 1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines()
                           if x.startswith("model name")), cpus=cpus, serial_cpu=cpus[0], pairs=PAIRS, warmups=1,
                binaries=identities, d3_golden=D3_PIN, d4_golden=D4_PIN, runner=digest(Path(__file__)),
                meter=digest(METER), path_counter=digest(HERE / "path_calls.c"), d14_runner=digest(D14),
                d3_generator=digest(D3 / "fixtures.py"), shapes={})
    for shape in SHAPES:
        # The largest shape needs 4096 files plus 129 directories.
        guard(folder, 5000)
        print("D15:", shape, file=sys.stderr, flush=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            work = Path(tmp)
            for name in ("meter", "path_calls.so"):
                os.link(folder / name, work / name)
            spec = inputs(work, shape)
            guard(work)
            inspect(work, shape, spec)
            group = data["shapes"][shape] = dict(oracle=spec, cases={})
            for mode, j in VARIANTS:
                os.sched_setaffinity(0, cpus[:1] if j == 1 else cpus)
                case = spec[mode]
                argv = ([] if j == 1 else ["--jobs", str(j)]) + case["args"]
                row = group["cases"][f"{mode}-j{j}"] = dict(argv=argv, profiles={}, pairs=[], warmup={})
                for arm in ARMS:
                    row["profiles"][arm] = profile([exes[arm], *argv], work, case, spec, arm == "old", j)
            if not args.controls:
                group["load_start"] = os.getloadavg()
                for i in range(-1, PAIRS):
                    for mode, j in VARIANTS[::1 if i % 2 == 0 else -1]:
                        os.sched_setaffinity(0, cpus[:1] if j == 1 else cpus)
                        row = group["cases"][f"{mode}-j{j}"]
                        order = ARMS if i % 2 == 0 else ARMS[::-1]
                        pair = dict(order=order)
                        for arm in order:
                            pair[arm] = timed([exes[arm], *row["argv"]], work, spec[mode])
                        if i == -1:
                            row["warmup"] = pair
                        else:
                            row["pairs"].append(pair)
                group["load_end"] = os.getloadavg()
                for name, row in group["cases"].items():
                    row["summary"] = s = summary(row["pairs"])
                    print(name, s["p50_delta_pct"], s["noise"], file=sys.stderr, flush=True)
            inspect(work, shape, spec)
    require(all(digest(p) == identities[k]["release"] and digest(p.with_suffix(".c")) ==
                identities[k]["emission"] for k, p in exes.items()), "artifacts changed")
    return data


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("old", "new", "scratch"):
        ap.add_argument("--" + name, type=Path, required=True)
    ap.add_argument("--cpus", nargs="+", type=int, required=True)
    ap.add_argument("--controls", action="store_true", help="verify both binaries; no timing")
    args = ap.parse_args()
    require(not os.getenv("LD_PRELOAD"), "remove external interposition first")
    require(len(set(args.cpus)) >= 4 and set(args.cpus) <= os.sched_getaffinity(0), "choose at least 4 CPUs")
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(), prefix="yv-d15-") as tmp:
        print(json.dumps(run(args, Path(tmp)), indent=2))

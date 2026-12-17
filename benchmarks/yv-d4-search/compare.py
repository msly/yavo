"""D4 search: preflight, four-arm interleaved comparison, separate ELF probes."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time

from stress import check, d3, matrix

d1, digest, require = d3.d1, d3.digest, d3.require
HERE = Path(__file__).resolve().parent
BASE = "110d62218fdc7f24d60bfb588b53d89a82ae2f8a"
ORIGINAL = "0e5126806e07172a16c6f7259c2820bb056377015832ef0fa639af9c46e33074"
EXTRA = HERE / "stress-golden.json"
COUNT_C = d3.HERE / "results/count.c"
WORKER = "examples/yv-search/workers.yv"


def guard(folder):
    require(shutil.disk_usage(folder).free >= 3 * 1024**3 + 256 * 1024**2,
            "insufficient disk space for a 3 GiB reserve")


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=d3.ROOT).decode().strip()


def prepare(args, work):
    """Both timed arms built from committed sources, same checkout layout."""
    candidate = git("rev-parse", "--verify", args.candidate + "^{commit}")
    require(git("diff", "--name-only", BASE, candidate) == WORKER,
            "candidate must differ only in search dispatch")
    compiler = args.compiler.resolve()
    zig = Path(os.environ["YAVO_HOME"]) / "toolchains/zig-x86_64-linux-0.17.1/zig"
    require(subprocess.check_output([zig, "version"]).strip() == b"0.17.1", "wrong Zig")
    require(digest(args.original) == ORIGINAL, "wrong historical binary")
    shutil.copy2(args.original, work / "original")
    command = ["build", "examples/yv-search/main.yv", "--release", "-o", "yv-search"]
    result = dict(compiler=digest(compiler), zig=digest(zig), build=command,
                  original=ORIGINAL, host=platform.platform(), sources={})
    for name, revision in [("old", BASE), ("new", candidate)]:
        source = work / name
        source.mkdir()
        # Export only tracked .yv inputs, not the developer's working tree.
        for rel in git("ls-tree", "-r", "--name-only", revision, "--",
                       "examples/yv-search", "std").splitlines():
            if rel.endswith(".yv"):
                path = source / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(subprocess.check_output(["git", "show", revision + ":" + rel],
                                                         cwd=d3.ROOT))
        subprocess.run([compiler, *command], cwd=source, check=True, timeout=180)
        result["sources"][name] = dict(commit=revision, worker=digest(source / WORKER),
                                      binary=digest(source / "yv-search"))
    subprocess.run([zig, "cc", "-std=c17", "-O2", "-target", "x86_64-linux-musl",
                    d1.METER, "-o", work / "meter"], check=True, timeout=180)
    for src in [COUNT_C, HERE / "waits.c"]:
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-fPIC", "-shared",
                        src, "-o", work / (src.stem + ".so"), "-ldl", "-pthread"], check=True)
    result.update({name: digest(work / name) for name in ("meter", "count.so", "waits.so")})
    return result


def order(index, original):
    # Pairs of blocks reverse all six positions. Also alternate which
    # build/job count leads, so new does not always follow old or vice versa.
    seq = [[("old", 1), ("new", 1), ("new", 4), ("old", 4)],
           [("new", 4), ("old", 4), ("old", 1), ("new", 1)],
           [("old", 4), ("new", 4), ("new", 1), ("old", 1)],
           [("new", 1), ("old", 1), ("old", 4), ("new", 4)]][index // 2 % 4]
    if original:
        seq.extend([("original", 1), ("original", 4)])
    return seq[::-1] if index % 2 else seq


def summarize(blocks):
    def samples(binary, jobs):
        return [m for block in blocks for m in block if m["build"] == binary and m["jobs"] == jobs]

    def stats(rows):
        return {key: d1.stats([m[key] for m in rows])
                for key in ("ms", "rss_kib", "system_s", "user_s", "voluntary_switches")}

    summary = {}
    for jobs in (1, 4):
        a, b = (samples(arm, jobs) for arm in ("old", "new"))
        require(len(a) == len(b) == 8, "lost measurements")
        # D1 computes the noise guard on each individual arm and on overlap.
        checks = {}
        for build in ("old", "new", "original"):
            rows = samples(build, jobs)
            timings = stats(rows)
            reasons = []
            if any(x["foreign_builds"] for x in rows):
                reasons.append("concurrent build")
            if any(x["other_busy_cores"] > .5 for x in rows):
                reasons.append("background CPU or steal")
            if any(x["rss_kib"] <= 0 for x in rows):
                reasons.append("unavailable peak RSS")
            if timings["ms"]["mad"] > .10 * timings["ms"]["median"]:
                reasons.append("high dispersion")
            checks[build] = dict(**timings, inconclusive=reasons)
        reduction = 100 * (1 - checks["new"]["ms"]["median"] / checks["old"]["ms"]["median"])
        checks.update(median_reduction_pct=reduction,
                      wins=sum(y["ms"] < x["ms"] for x, y in zip(a, b, strict=True)))
        summary[str(jobs)] = checks
    return summary


def wall(exes, work, folder, spec):
    require(not d1.foreign(), "other build active")
    result = dict(warmup=[], measured=[])
    for group, n in (("warmup", 2), ("measured", 8)):
        for i in range(n):
            guard(folder)
            block = []
            for name, jobs in order(i, True):
                arm = "before" if jobs == 1 else "after"  # D3's names denote job count only.
                row = d3.trial(exes[name], work / "meter", folder, spec, arm)
                row.pop("arm")
                require(row["jobs"] == jobs, "arm mismatch")
                usage = json.loads((folder / "usage").read_bytes())["rusage"]
                row.update(build=name, voluntary_switches=usage["voluntary_context_switches"])
                block.append(row)
            result[group].append(block)
    result["summary"] = summarize(result["measured"])
    return result


def instrument(exe, shim, jobs, folder, spec):
    fd = os.memfd_create("yv-search-profile")
    try:
        env = dict(d1.environment(), LD_PRELOAD=str(shim), YV_PROFILE_FD=str(fd))
        p = subprocess.run([exe, "-j", str(jobs), *spec["args"]], env=env, cwd=folder,
                           pass_fds=(fd,), capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
        d3.compare(shim.stem, p.returncode, p.stdout, p.stderr, spec)
        os.lseek(fd, 0, os.SEEK_SET)
        slots = {}
        with os.fdopen(fd, "r", closefd=False) as f:
            for line in f:
                slot, key, value = line.split()
                slots.setdefault(int(slot), {})[key] = int(value)
        require(set(slots) == set(range(1 if jobs == 1 else jobs + 1)), "missing thread")
        total = {k: sum(s[k] for s in slots.values()) for k in slots[0]}
        return dict(jobs=jobs, total=total, main=slots[0])
    finally:
        os.close(fd)


def profile(exes, work, folder, spec):
    result = {}
    for shim, n in (("count.so", 3), ("waits.so", 8)):
        result[shim] = [[dict(build=name, **instrument(exes[name], work / shim, jobs, folder, spec))
                         for name, jobs in order(i, False)] for i in range(n)]
    return result


def decision(workloads):
    reasons = []
    for shape, data in workloads.items():
        for j, comparison in data["summary"].items():
            for arm in ("old", "new"):
                for reason in comparison[arm]["inconclusive"]:
                    reasons.append(f"{shape}/j{j}/{arm}: {reason}")
            if shape == "tree" and j == "4":
                if comparison["median_reduction_pct"] < 10 or comparison["wins"] < 7:
                    reasons.append("insufficient stable small-file improvement")
            elif comparison["median_reduction_pct"] < -5:
                reasons.append(f"{shape}/j{j}: regression >5%")
    return {"promote": not reasons, "blockers": reasons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "check", "bench", "profile"])
    parser.add_argument("work", type=Path)
    parser.add_argument("--candidate")
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("--original", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    if args.mode == "prepare":
        work.mkdir(parents=True)
        guard(work)
        save(work / "prepare.json", prepare(args, work))
        return
    guard(work)
    out = work / (args.mode + ".json")
    require(not out.exists(), "do not overwrite a prior receipt")
    record = json.loads((work / "prepare.json").read_bytes())
    exes = {k: work / k / "yv-search" for k in ("old", "new")}
    exes["original"] = work / "original"
    manifest = json.loads(d3.GOLDEN.read_bytes())
    require(digest(d3.GOLDEN) == d3.PIN, "D3 fixture changed")
    require(digest(EXTRA) == "ebb12b1ae4aad254987129535cd80e353ce769db93e1240ed6da67eb8131447c",
            "stress fixture changed")

    def verify():
        for k, v in record["sources"].items():
            require(digest(exes[k]) == v["binary"], "binary changed")
            require(digest(work / k / WORKER) == v["worker"], "worker source changed")
        require(digest(exes["original"]) == ORIGINAL, "original changed")
        for name in ("meter", "count.so", "waits.so"):
            require(record[name] == digest(work / name), "meter/interposer changed")

    verify()
    files = [d3.GOLDEN, d3.HERE / "fixtures.py", d3.HERE / "verify.py", COUNT_C, EXTRA,
             HERE / "waits.c", HERE / "stress.py", Path(__file__).resolve()]
    report = dict(mode=args.mode, preparation=digest(work / "prepare.json"),
                  bindings={**d1.bindings(), **{str(f.relative_to(d3.ROOT)): digest(f) for f in files}},
                  platform=platform.platform(), allowed_cpus=sorted(os.sched_getaffinity(0)),
                  cpu=d1.perf.host_record()["cpu_model"], started_ns=time.time_ns())
    if args.mode == "check":
        report["passed"] = {}
        for name, exe in exes.items():
            guard(work)
            with TemporaryDirectory(dir=work) as tmp:
                folder = Path(tmp)
                basic = d3.check(exe, folder, manifest, True)["passed"]
                extra = matrix(folder)
                require(extra == json.loads(EXTRA.read_bytes()), "extra oracle changed")
                tests = check(exe, folder, extra)
                report["passed"][name] = {"d3": basic, "d4": tests}
                print(name, len(basic), len(tests), flush=True)
    else:
        preflight = json.loads((work / "check.json").read_bytes())
        require(preflight["preparation"] == report["preparation"] and
                preflight["bindings"] == report["bindings"] and
                set(preflight["passed"]) == set(exes), "preflight invalid")
        report["workloads"] = {}
        for name, spec in manifest["workloads"].items():
            guard(work)
            with TemporaryDirectory(dir=work) as tmp:
                folder = Path(tmp)
                require(d3.fx.describe(name, folder) == spec, "oracle or input changed")
                d3.verify_inputs(folder, name, spec)
                op = wall if args.mode == "bench" else profile
                result = op(exes, work, folder, spec["rows"])
                report["workloads"][name] = result
                d3.verify_inputs(folder, name, spec)
                print(name, "completed", flush=True)
        if args.mode == "bench":
            report["decision"] = decision(report["workloads"])
            print(report["decision"])
    verify()
    report["finished_ns"] = time.time_ns()
    save(out, report)


if __name__ == "__main__":
    main()

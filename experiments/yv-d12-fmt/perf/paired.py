"""Linux-only D11/D12 paired formatter observations; not part of the compiler."""
import argparse
from hashlib import sha256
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
D11 = ROOT / "experiments/yv-d11-fmt/perf"
sys.path.insert(0, str(D11))
import run as d11

perf, require = d11.perf, d11.require
REF = json.loads((D11 / "final-linux-x64.json").read_text())
APP = ROOT / "examples/log-stats/main.yv"
APP_SHA = "48d1409c7974e7cee728e01abc6ac23e7e1979b1727311e24846854dbc9547ff"
BIG_SHA = "cdeac4bcec72d93a96c21546ad5033f91b649453396898b7b22fdcde0b82b849"
FLAGS = ["cc", "-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s", "-mcpu=baseline"]
FIXTURES_SHA = "802567a0a81bb119373912dbc93d8316a85fb17415ffd7bbc4849617ac3e2453"
WARM, PAIRS = 2, 8
OLD, NEW = "d11", "d12"


def identity(binary, receipt):
    data = json.loads(receipt.read_bytes())
    digest = perf.digest(binary)
    require(data["passed"] and all(data["checks"].values()) and
            data["s1_sha256"] == data["s2_sha256"] == digest, "unverified native executable")
    steps = [x for x in data["steps"] if x["label"] in ("build-s1", "build-s2")]
    require(len(steps) == 2 and all(len(x["argv"]) == 13 and x["argv"][1:8] == FLAGS and
            x["argv"][8] == "-I" and x["argv"][-2] == "-o"
            for x in steps), "unexpected seed flags")
    return {"sha256": digest, "bytes": binary.stat().st_size, "receipt_sha256": perf.digest(receipt),
            "zig_sha256": data["zig"]["sha256"], "zig_version": data["zig"]["version"],
            "source_sha256": data["c1"]["sha256"]}


def validate(argv, code, stdout, stderr, folder):
    sources = {}
    for file in argv:
        if file.endswith(".yv"):
            p = folder / file
            sources[file] = {"bytes": p.stat().st_size, "sha256": perf.digest(p)}
    return {"argv": argv, "exit": code, "stdout_sha256": sha256(stdout).hexdigest(),
            "stderr": stderr.decode(), "inputs": sources}


def prepare(binary, root):
    cases, files = {}, {}
    for name, data in [*d11.inputs(), ("generated-16384", d11.generated(16384))]:
        folder = root / name.replace("/", "-")
        folder.mkdir()
        if name == "generated-16384":
            require(sha256(data).hexdigest() == BIG_SHA, "larger fixture changed")
        # Same corpus, indentation mutation, idempotence and syntax probes as D11.
        items = d11.prepare(binary, binary, folder, name, data)
        if name == "generated-8192":
            items["stdout_changed"] = (["fmt", "changed.yv"], 0, items["stdout"][2])
        if name == "generated-1024":
            items["ordinary_check"] = (["check", "original.yv"], 0, b"")
        for mode, (argv, code, stdout) in items.items():
            proc = subprocess.run([binary, *argv], cwd=folder, timeout=30, capture_output=True)
            require(proc.returncode == code and proc.stdout == stdout and
                    bool(proc.stderr) == (code == 1), f"D11 reference failed: {name}/{mode}")
            if name in REF["cases"] and mode in REF["cases"][name]:
                ref = REF["cases"][name][mode]
                require(ref["sha256"] == perf.digest(folder / argv[-1]) and code == ref["exit"] and
                        argv == ref["argv"], "D11 fixture drift")
                require(sha256(items["stdout"][2]).hexdigest() == REF["cases"][name]["clean"]["sha256"],
                        "D11 formatted output drift")
            cases[f"{name}/{mode}"] = (folder, validate(argv, code, stdout, proc.stderr, folder))
        if name in ("generated-1024", "generated-8192"):
            # Distinct private regular files: alternating changed/clean, no links.
            names, expected = [], b""
            for i in range(32 if name == "generated-1024" else 8):
                filename = f"copy {i:02d}.yv"
                names.append(filename)
                changed = i % 2 == 0
                shutil.copyfile(folder / ("changed.yv" if changed else "clean.yv"), folder / filename)
                if changed:
                    expected += (filename + "\n").encode()
                if i + 1 in (1, 8, 32):
                    argv = ["fmt", "--check", *names]
                    cases[f"{name}/batch_{i + 1}"] = (folder, validate(argv, 3, expected, b"", folder))
    folder = root / "app"
    folder.mkdir()
    require(perf.digest(APP) == APP_SHA, "ordinary app changed")
    shutil.copyfile(APP, folder / "main.yv")
    for mode, argv in [("check", ["check", "main.yv"]),
                       ("build", ["build", "main.yv", "--release", "-o", "log-stats"])]:
        cases[f"log-stats/{mode}"] = (folder, validate(argv, 0, b"", b"", folder))
    for folder, case in cases.values():
        for file in case["inputs"]:
            files[folder / file] = d11.details(folder / file)
    return cases, files


def ensure_space(folder):
    require(shutil.disk_usage(folder).free >= 3_000_000_000 + (96 << 20), "3 GB reserve at risk")


def quiet(folder):
    ensure_space(folder)
    require(not perf.foreign_builds(perf.proc_table()), "foreign compiler active")


def sample(root, executable, folder, case, env, builds):
    argv = case["argv"]
    if argv[0] == "build":
        (folder / "log-stats").unlink(missing_ok=True)  # private app output, never an input
    cmd = [root / "meter", root / "usage", root / "out", root / "err", "60", "--", executable, *argv]
    p = subprocess.run(cmd, cwd=folder, timeout=70, env=env)
    u = json.loads((root / "usage").read_bytes())
    err = (root / "err").read_bytes()
    require(not u["signal"] and not u["timed_out"] and p.returncode == u["exit_code"] == case["exit"]
            and perf.digest(root / "out") == case["stdout_sha256"] and err == case["stderr"].encode(),
            f"{argv}: {p.returncode}: {err[:200]!r}")
    if argv[0] == "build":
        out = folder / "log-stats"
        run = subprocess.run([out, "-"], cwd=folder, input=b"INFO msg\nWARN msg\nbad\n",
                             capture_output=True, timeout=5, env=env)
        require(run.returncode == 0 and not run.stderr and
                run.stdout == b"DEBUG=0 INFO=1 WARN=1 ERROR=0 malformed=1\n", "build probe changed")
        builds.add(perf.digest(out))
    r = u["rusage"]
    return [round(u["elapsed_seconds"] * 1000, 6), r["maxrss_kib"],
            round((r["user_seconds"] + r["system_seconds"]) * 1000, 6), r["major_faults"],
            r["involuntary_context_switches"]]


def spread(values):
    mid = median(values)
    return dict(zip(("p50", "mad", "min", "max"),
                    (round(x, 6) for x in (mid, median(abs(x - mid) for x in values), min(values), max(values)))))


def summary(rows):
    result = {}
    for index, field in enumerate(["ms", "peak_kib"]):
        a, b = ([r[arm][index] for r in rows] for arm in (OLD, NEW))
        result[field] = {OLD: spread(a), NEW: spread(b),
                         "paired_reduction_pct": spread([100 * (1 - y / x) for x, y in zip(a, b)]),
                         "lower_count": sum(y < x for x, y in zip(a, b)),
                         "max_reduction_pct": round(100 * (1 - max(b) / max(a)), 6)}
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for option in ("d11", "d12", "zig", "scratch"):
        ap.add_argument("--" + option, required=True, type=Path)
    ap.add_argument("--cpu", required=True, type=int)
    args = ap.parse_args()
    os.sched_setaffinity(0, {args.cpu})
    programs = {OLD: args.d11.resolve(), NEW: args.d12.resolve()}
    info = {k: identity(v, v.parent / "receipt.json") for k, v in programs.items()}
    zig = args.zig.resolve()
    require(info[OLD]["zig_sha256"] == info[NEW]["zig_sha256"] == perf.digest(zig), "Zig mismatch")
    require(info[OLD]["sha256"] != info[NEW]["sha256"], "same executable")
    require(perf.digest(d11.__file__) == REF["harness"] and perf.digest(d11.METER) == REF["meter_source"],
            "D11 harness or wait4 source drift")
    quiet(args.scratch)
    with tempfile.TemporaryDirectory(prefix="d12-pairs-", dir=args.scratch.resolve()) as path:
        root = Path(path)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("YAVO_", "ZIG_"))}
        env.update(YAVO_HOME=str(zig.parents[2]), TMPDIR=str(root), ZIG_GLOBAL_CACHE_DIR=str(root / "global"),
                   ZIG_LOCAL_CACHE_DIR=str(root / "local"))
        subprocess.run(["cc", "-O2", "-std=c17", d11.METER, "-o", root / "meter"], check=True, env=env)
        cases, files = prepare(programs[OLD], root)
        frozen = json.dumps({k: case for k, (_, case) in cases.items()}, sort_keys=True).encode()
        require(sha256(frozen).hexdigest() == FIXTURES_SHA, "input or reference result changed")
        result = {"fixtures_sha256": FIXTURES_SHA, "schema": "yv-d12-fmt-linux/1", "kernel": platform.release(), "arch": platform.machine(),
                  "input_reference": perf.digest(D11 / "final-linux-x64.json"),
                  "d11_original_binary": info[OLD]["sha256"] == REF["yavo"],
                  "cpu_model": next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")),
                  "cpu": sorted(os.sched_getaffinity(0)), "load_start": os.getloadavg(),
                  "executables": info, "cc_flags": FLAGS, "harness": perf.digest(__file__),
                  "meter_source": perf.digest(d11.METER), "meter": perf.digest(root / "meter"),
                  "warm_pairs": WARM, "retained_pairs": PAIRS, "fields": ["wall_ms", "wait4_peak_kib",
                  "cpu_ms", "major_faults", "involuntary_switches"], "cases": {}}
        builds = {OLD: set(), NEW: set()}
        for idx, (key, (folder, case)) in enumerate(cases.items()):
            rows = []
            for i in range(WARM + PAIRS):
                quiet(root)
                order = [OLD, NEW] if (idx + i) % 2 == 0 else [NEW, OLD]
                row = {"first": order[0]}
                for arm in order:
                    row[arm] = sample(root, programs[arm], folder, case, env, builds[arm])
                if i >= WARM:
                    rows.append(row)
            result["cases"][key] = dict(case, samples=rows, summary=summary(rows))
            print(f"{idx + 1}/{len(cases)} {key}", file=sys.stderr, flush=True)
        quiet(root)
        require(all(d11.details(f) == stamp for f, stamp in files.items()), "input mutation")
        require(all(perf.digest(path) == info[k]["sha256"] for k, path in programs.items()), "compiler changed")
        result["load_end"] = os.getloadavg()
        result["build_probe_sha256"] = {k: sorted(v) for k, v in builds.items()}
        result["inputs_unchanged"] = True
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

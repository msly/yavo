"""Serial paired YV-D1 compiler measurement, Linux x86_64 only; not an application benchmark."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

import probe
from regression import many_files

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/ci"))
sys.path.insert(0, str(ROOT / "tools/seed"))
import perf_support as perf
import seed


def checked(condition, why):
    if not condition:
        raise RuntimeError(why)


def prepare(directory, before, after, zig, env):
    directory.mkdir(parents=True)
    files = {}
    for lane, src in [("baseline", before), ("candidate", after)]:
        measured = directory / (lane + "-probe.c")
        measured.write_text(probe.instrument(src.read_text()))
        for c, name in ((src, lane), (measured, lane + "-probe")):
            out = directory / name
            subprocess.run([zig, "cc", *seed.CC_FLAGS, "-I", ROOT / "compiler/runtime",
                            c, "-o", out], check=True, env=env)
            files[name] = {"c_sha256": perf.digest(c), "sha256": perf.digest(out)}
    subprocess.run([zig, "cc", "-std=c17", "-O2", ROOT / "tools/ci/perf_wait4.c",
                    "-o", directory / "meter"], check=True, env=env)
    perf.save(directory / "compilers.json", files)


def summary(rows):
    groups = {}
    for row in rows:
        values = groups.setdefault(row["test"] + "/" + row["lane"], {})
        for key, value in row["metrics"].items():
            values.setdefault(key, []).append(value)
    result = {}
    for name, metrics in groups.items():
        result[name] = {}
        for key, sample in metrics.items():
            mid = statistics.median(sample)
            result[name][key] = {"median": mid, "min": min(sample), "max": max(sample),
                                 "mad": statistics.median(abs(x-mid) for x in sample)}
    return result


def measure(directory, tools, mode, rounds, env, zig):
    directory.mkdir(parents=True)
    meter = perf.Meter(tools / "meter", directory / "raw")
    record = json.loads((tools / "compilers.json").read_bytes())
    for name, meta in record.items():
        checked(perf.digest(tools / name) == meta["sha256"], f"{name} identity changed")
    rows = []
    host = perf.host_record()
    lanes = ["baseline", "candidate"]
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        project = Path(temp)
        expected = many_files(project)
        source = (project / "main.yv").read_bytes()
        inputs = {p.name: perf.digest(p) for p in sorted(project.glob("*.yv"))}
        c_file = project / "generated.c"
        binary = project / "app"

        def sample(lane, task, n, cache, probed):
            suffix = "-probe" if probed else ""
            compiler = tools / (lane + suffix)
            label = f"{lane}-{task}{suffix}-{n}"
            invocation = [compiler, task.split("_")[0], "main.yv"]
            if task == "emit-c":
                invocation += ["-o", c_file]
            elif task.startswith("build"):
                invocation += ["--release", "--emit-c", c_file, "-o", binary]
            c_file.unlink(missing_ok=True)
            binary.unlink(missing_ok=True)
            child = dict(env, YAVO_NO_CACHE="1", ZIG_GLOBAL_CACHE_DIR=str(cache / "global"),
                         ZIG_LOCAL_CACHE_DIR=str(cache / "local"))
            raw = meter.run(label, invocation, project, child, timeout=120)
            err = Path(raw["stderr"]["path"]).read_bytes()
            checked(not Path(raw["stdout"]["path"]).read_bytes(), "unexpected compiler stdout")
            metrics = {"elapsed_ms": raw["elapsed_seconds"] * 1000,
                       "rss_kib": raw["rusage"]["maxrss_kib"]}
            if probed:
                checks = probe.decode(err, task.startswith("build"))
                checked(len(err.splitlines()) == 1, "unexpected probe diagnostics")
                metrics.update({k + "_ms": t / 1e6 for k, t in checks.items()})
                metrics["other_ms"] = metrics["elapsed_ms"] - sum(checks.values()) / 1e6
                checked(metrics["other_ms"] >= 0, "invalid phase timings")
            else:
                checked(not err, "unexpected compiler stderr")
            row = {"test": task + suffix, "lane": lane, "round": n, "metrics": metrics,
                   "loadavg": raw["host_before"]["load_average"],
                   "source_sha256": perf.digest(project / "main.yv")}
            if task != "check":
                row["c_sha256"] = perf.digest(c_file)
            if task.startswith("build"):
                run = subprocess.run([binary], capture_output=True, check=True, timeout=10, env=env)
                checked(run.stdout == expected and run.stderr == b"", "application oracle changed")
                row["binary_sha256"] = perf.digest(binary)
            if n:
                rows.append(row)
            return row

        if mode in ("frontend", "all"):
            reference = set()
            for n in range(1, rounds+1):
                for task, probed in [("check", False), ("emit-c", False), ("check", True),
                                     ("emit-c", True)]:
                    for lane in (lanes if n % 2 else lanes[::-1]):
                        row = sample(lane, task, n, project / "unused", probed)
                        if task == "emit-c":
                            reference.add(row["c_sha256"])
            checked(len(reference) == 1, "probe or optimization changed generated C")

        if mode in ("build", "all"):
            # The OS page cache is intentionally not dropped. One independent
            # private Zig global/local pair is warmed per compiler, not per edit.
            for lane in lanes:
                sample(lane, "build_warm", 0, project / lane, True)
            digests = set()
            for n in range(1, rounds+1):
                (project / "main.yv").write_bytes(b"// D1 edit\n"*n + source)
                generated, binaries = set(), set()
                for task in (["build_cold", "build_warm"] if n % 2 else ["build_warm", "build_cold"]):
                    for lane in (lanes if n % 2 else lanes[::-1]):
                        with tempfile.TemporaryDirectory(dir=project) as fresh:
                            cache = Path(fresh) if task == "build_cold" else project / lane
                            if task == "build_cold":
                                checked(not any(cache.iterdir()), "not a cold Zig cache")
                            row = sample(lane, task, n, cache, True)
                            generated.add(row["c_sha256"])
                            binaries.add(row["binary_sha256"])
                checked(len(generated) == len(binaries) == 1, "cold/warm or lane output changed")
                digests.update(generated)
            checked(len(digests) == rounds, "edits did not change the generated C")
    report = {"schema": "yv-d1-compiler/1", "rounds": rounds, "host": host,
              "zig": perf.identity(zig), "inputs": inputs,
              "expected_stdout_sha256": hashlib.sha256(expected).hexdigest(),
              "tools": record, "summary": summary(rows), "samples": rows}
    perf.save(directory / "report.json", report)
    for k, value in report["summary"].items():
        v = value["elapsed_ms"]
        print(f"{k:<32} {v['median']:.3f} ms [{v['min']:.3f}, {v['max']:.3f}]"
              f"  RSS median/peak {value['rss_kib']['median']}/{value['rss_kib']['max']} KiB")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tools", type=Path, required=True)
    p.add_argument("--prepare", nargs=2, type=Path, metavar=("BEFORE_C", "AFTER_C"))
    p.add_argument("--mode", choices=("frontend", "build", "all"), default="all")
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--output", type=Path)
    cfg = p.parse_args()
    if cfg.rounds < 5 or not (cfg.prepare or cfg.output):
        p.error("supply --prepare and/or --output; measure at least five rounds")
    env, _ = seed.rust_free_environment()
    for key in list(env):
        if key.startswith(("YAVO_", "ZIG_")) and key != "YAVO_HOME":
            del env[key]
    env["YAVO_HOME"] = str(Path(env.get("YAVO_HOME", Path.home() / ".yavo")).resolve())
    version = json.loads(seed.SEED_JSON.read_bytes())["zig_version"]
    zig = Path(env["YAVO_HOME"]) / "toolchains" / f"zig-x86_64-linux-{version}" / "zig"
    checked(subprocess.check_output([zig, "version"], env=env).decode().strip() == version,
            "wrong Zig version")
    if cfg.prepare:
        prepare(cfg.tools.resolve(), *[x.resolve() for x in cfg.prepare], zig, env)
    if cfg.output:
        measure(cfg.output.resolve(), cfg.tools.resolve(), cfg.mode, cfg.rounds, env, zig)


if __name__ == "__main__":
    main()

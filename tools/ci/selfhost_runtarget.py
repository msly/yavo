#!/usr/bin/env python3
"""Qualify explicit run targets on the actual bootstrap producers for this host."""
from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as execution
import selfhost_diagnostics as diagnostics
import selfhost_driver as driver
import selfhost_driverjson as streams

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "selfhost/tests/runtarget85"
PROBE = streams.FIXTURES / "native_probe.c"


def require(test, message):
    if not test:
        raise ValueError(message)


def cases_for(manifest, prior, host, platform):
    targets = manifest["targets"]
    arch, system = host.split("-")
    matching = [t for t in targets if t.split("-")[:2] == [arch, system]]
    require(len(matching) == 1, "expected one matching host target")
    native = matching[0]
    tokens = {"@host": native,
              "@other_arch": next(t for t in targets if t.split("-")[1] == system and t != native),
              "@other_os": next(t for t in targets if t.split("-")[0] == arch and t.split("-")[1] != system)}
    bases = {c["id"]: c for c in prior["cases"]}
    cases = []
    for item in manifest["cases"]:
        if platform not in item.get("platforms", ("linux", "darwin", "win32")):
            continue
        case = copy.deepcopy(bases[item["base"]])
        case.update(id=item["id"], arguments=[tokens.get(s, s) for s in item["arguments"]])
        operands = case["arguments"]
        at = operands.index("--target") + 1
        target = operands[at] if at < len(operands) else None
        case["target_operand"] = target
        diag = item.get("diagnostic")
        if "matrix_target" in item and target != native:
            case.update(kind="usage", phase="usage", backend="trap",
                        expected=copy.deepcopy(bases["usage_unknown_before_read"]["expected"]))
            diag = "@foreign"
        if diag is not None:
            case["diagnostic"] = manifest["foreign_diagnostic"].replace("@target", target) if diag == "@foreign" else diag
        if "environment" in item:
            case["environment"] = item["environment"]
        if "real_tail" in item:
            case["expected"]["stdout_tail_hex"] = item["real_tail"].encode("utf-8").hex()
        cases.append(case)
    return native, cases


def load_contract(bound):
    freeze = json.loads((SUITE / "freeze.json").read_bytes())
    driver.bind(bound, SUITE / "freeze.json")
    require(freeze["schema"] == "yavo-runtarget85-freeze/1" and freeze["independent_expectations"], "freeze")
    for name, sha in freeze["sha256"].items():
        path = (ROOT / name).resolve()
        require(path.is_relative_to(ROOT) and driver.bind(bound, path)["sha256"] == sha, "frozen input " + name)
    manifest = json.loads((SUITE / "cases.json").read_bytes())
    prior, oracle = streams.load_contract(bound)
    require(manifest["baseline"] == freeze["baseline"] and manifest["schema"] == "yavo-runtarget85-cases/1", "manifest")
    ids = [c["id"] for c in manifest["cases"]]
    require(len(ids) == len(set(ids)) == manifest["case_count"] == freeze["case_count"] == 30, "inventory")
    targets = manifest["targets"]
    require(targets == [c["matrix_target"] for c in manifest["cases"] if "matrix_target" in c]
            and targets == json.loads((SUITE.parent / "buildtarget84/cases.json").read_bytes())["targets"], "six target rows")
    controls = {}
    for target in targets:
        arch, system = target.split("-")[:2]
        platform = {"linux": "linux", "windows": "win32", "macos": "darwin"}[system]
        native, cases = cases_for(manifest, prior, arch + "-" + system, platform)
        matrix = [c for c in cases if c["id"].startswith("target_")]
        require([c["target_operand"] for c in matrix if c["kind"] == "real_run"] == [native] and
                sum(c["kind"] == "usage" for c in matrix) == 5, "matrix selection for " + target)
        require(len(cases) == (29 if platform == "win32" else 30), "per-platform inventory")
        controls[target] = len(cases)
    return manifest, prior, oracle, controls


def run_case(case, compiler, cwd, log, probe, version, zig_home, cache, timeout, sources, oracle, bound, row):
    source = sources[case["source"]]
    argv, env, _, identities, _ = streams.materialize(case, source, cwd, oracle, probe, version, zig_home, cache, bound)
    before = diagnostics.inventory(cwd)
    mode = case.get("probe_mode")
    barrier = streams.PrefixBarrier(source, cwd, log / "stdout.bin", oracle) if mode == "prefix-barrier" else None
    if barrier:
        barrier.start()
    try:
        rec, out, err = execution.execute([compiler, *argv], log, cwd, os.environ, env, timeout,
                                          stdin=bytes.fromhex(case["stdin_hex"]))
    finally:
        if barrier:
            row["prefix_barrier"] = barrier.finish()
    row.update(command=rec, target=case["target_operand"], sources=identities)
    require(not rec["timed_out"] and not rec["launch_error"], "timeout or launch failure")
    failures = oracle.check_result(source, case, out, err, rec["exit_code"], cwd)
    require(not failures, f"{failures}; exit={rec['exit_code']} stderr={err[:220]!r} stdout tail={out[-140:]!r}")
    if "diagnostic" in case:
        require(err.startswith((case["diagnostic"] + "\nusage:").encode()), "usage diagnostic/precedence: " + repr(err))
    captures = set()
    if barrier:
        require(not row["prefix_barrier"]["errors"] and row["prefix_barrier"]["observed_before_backend_release"],
                "live JSON prefix: " + repr(row["prefix_barrier"]))
        captures.add("prefix-observed.marker")
    if case["backend"] == "probe":
        backend = driver.read_probe_arguments(cwd / "backend-argv.bin")
        opt = argv[:argv.index("--")] if "--" in argv else argv
        private = Path(backend[-4])
        expected_probe = Path(env["YAVO_HOME"]) / "toolchains" / ("zig-" + driver.host_key() + "-" + version) / ("zig" + driver.EXE)
        flags = ["cc", "-std=c17", "-fno-strict-aliasing", "-target", case["target_operand"], "-DYV_ALLOC_CHECK"]
        flags += ["-O2", "-s"] if "--release" in opt else ["-O0", "-g"]
        program = private / ("program" + driver.EXE)
        require(len(backend) == 1 + len(flags) + 5 and Path(backend[0]).resolve() == expected_probe.resolve()
                and backend[1:-5] == flags and backend[-5] == "-I" and private.is_absolute()
                and private.parent == cwd / "temporary" and Path(backend[-3]) == private / "main.c"
                and backend[-2] == "-o" and Path(backend[-1]) == program, "explicit backend argv: " + repr(backend))
        row["backend_argv"] = backend
        captures.add("backend-argv.bin")
        if mode in ("prefix-barrier", "run-raw", "run-exit-dirty", "run-signal"):
            child = driver.read_probe_arguments(cwd / "child-argv.bin")
            require(Path(child[0]) == program and child[1:] == argv[argv.index("--") + 1:], "raw child argv")
            row["child_argv"] = child
            captures.add("child-argv.bin")
        if "recorded_stdin_hex" in case["expected"]:
            require((cwd / "child-stdin.bin").read_bytes() == bytes.fromhex(case["expected"]["recorded_stdin_hex"]),
                    "raw child stdin")
            captures.add("child-stdin.bin")
    issues, residue = driver.inspect_cleanup(cwd, case["expected"]["temporary"])
    require(not issues, "temporary cleanup: " + repr(issues))
    row["temporary_residue"] = residue
    captures.update((Path("temporary") / name).as_posix() for name in residue)
    after = diagnostics.inventory(cwd)
    require(set(after) - set(before) == captures and all(after.get(name) == value for name, value in before.items()),
            "unexpected filesystem effects: " + repr((set(after) ^ set(before)) ^ captures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--candidate", type=Path)
    modes.add_argument("--bootstrap-output", type=Path)
    modes.add_argument("--check-contract", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-runtarget")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--zig-cache", type=Path, help="Reuse local/ and global/ Zig caches under this directory")
    args = parser.parse_args()
    bound = {}
    manifest, prior, oracle, controls = load_contract(bound)
    if args.check_contract:
        print(json.dumps({"status": "passed", "host_inventories": controls}))
        return 0
    require(args.timeout > 0, "positive timeout required")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    native, cases = cases_for(manifest, prior, driver.host_key(), sys.platform)
    report = {"schema": "yavo-selfhost-runtarget-acceptance/1", "formal": not args.candidate,
              "status": "running", "platform": sys.platform, "host": driver.host_key(), "target": native,
              "work": str(work), "applicable_cases": [c["id"] for c in cases], "cases": []}

    def save():
        for directory in (work, output):
            driver.save(directory / "receipt.json", report)

    try:
        version = driver.lock_version()
        if args.candidate:
            drivers = [("candidate", args.candidate.resolve())]
            zig = driver.installed_zig(version)
        else:
            drivers, report["bootstrap"] = driver.bootstrap_drivers(args.bootstrap_output or ROOT / "compiler/target/ci/selfhost", bound)
            zig = Path(report["bootstrap"]["zig"]["path"])
        require(zig.parent.name == "zig-" + driver.host_key() + "-" + version, "locked host Zig")
        report["drivers"] = [{"id": label, **driver.bind(bound, binary)} for label, binary in drivers]
        for path in (__file__, streams.__file__, driver.__file__, diagnostics.__file__, execution.__file__, PROBE, zig,
                     SUITE.parent / "buildtarget84/cases.json", ROOT / "compiler/toolchain.lock"):
            driver.bind(bound, path)
        with tempfile.TemporaryDirectory(prefix="yavo-runtarget-cache-") as temp:
            cache = args.zig_cache.resolve() if args.zig_cache else Path(temp)
            probe = work / ("native-probe" + driver.EXE)
            flags = [zig, "cc", "-std=c17", "-O2", "-s", PROBE, "-o", probe]
            if os.name == "nt":
                flags.append("-municode")
            cmd, _, err = execution.execute(flags, work / "probe-build", work, os.environ, {
                "ZIG_GLOBAL_CACHE_DIR": str(cache / "global"), "ZIG_LOCAL_CACHE_DIR": str(cache / "local")}, args.timeout)
            report["probe_build"] = cmd
            require(driver.completed(cmd) and probe.is_file(), "probe build: " + repr(err[:220]))
            driver.bind(bound, probe)
            for label, binary in drivers:
                for case in cases:
                    row = {"id": case["id"], "driver": label, "kind": case["kind"], "backend": case["backend"], "passed": False}
                    try:
                        run_case(case, binary, work / "cases" / label / case["id"], work / "commands" / label / case["id"],
                                 probe, version, zig.parent.parent.parent, cache, args.timeout, prior["sources"], oracle, bound, row)
                        row["passed"] = True
                    except Exception as error:
                        row["error"] = repr(error)
                    report["cases"].append(row)
                    print(label + "/" + case["id"] + ": " + ("PASS" if row["passed"] else row["error"]), flush=True)
                save()
        require(all(execution.digest(path) == sha for path, sha in bound.items()), "bound input changed")
        report["case_count"] = len(report["cases"])
        report["passed"] = sum(r["passed"] for r in report["cases"])
        report["failed"] = report["case_count"] - report["passed"]
        require(report["case_count"] == len(cases) * len(drivers) and not report["failed"], "failed or missing cases")
        report["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as error:
        report.update(status="failed", error=repr(error))
        print("FAIL: " + repr(error), flush=True)
    finally:
        report["input_identities"] = bound
        save()
    return 0 if report["status"] in ("preliminary_passed", "passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

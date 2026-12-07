#!/usr/bin/env python3
"""Qualify process.runWith on the actual bootstrap producers for this host."""
from __future__ import annotations

import argparse
import errno
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as execution
import selfhost_diagnostics as diagnostics
import selfhost_driver as driver

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "selfhost/tests/process87"
PLATFORM = {"linux": "linux", "darwin": "darwin", "win32": "win32"}[sys.platform]
SCENARIO_COUNT = 17
REJECT_COUNT = 7


def require(test, message):
    if not test:
        raise ValueError(message)


def load_contract():
    manifest = json.loads((SUITE / "cases.json").read_bytes())
    require(manifest["schema"] == "yavo-process87-cases/1", "manifest schema")
    scenarios, rejects = manifest["scenarios"], manifest["rejects"]
    ids = [c["id"] for c in scenarios + rejects]
    require(len(ids) == len(set(ids)) and len(scenarios) == SCENARIO_COUNT and len(rejects) == REJECT_COUNT,
            "case inventory")
    parent = (SUITE / "parent.yv").read_text(encoding="utf-8")
    for case in scenarios:
        require('scenario == "' + case["scenario"] + '"' in parent, "parent implements " + case["scenario"])
        require(set(case["platforms"]) <= {"linux", "darwin", "win32"}, "platforms: " + case["id"])
    for case in rejects:
        require((SUITE / "reject" / case["file"]).is_file(), "reject source " + case["file"])
        require(case["first_line"].startswith(case["file"] + ":"), "reject location " + case["id"])
    require(sorted(p.name for p in (SUITE / "reject").glob("*.yv")) == sorted(c["file"] for c in rejects),
            "every reject source is listed")
    return manifest


def build_child(zig, work, cache, timeout):
    child = work / ("child" + driver.EXE)
    flags = [zig, "cc", "-std=c17", "-O2", SUITE / "child.c", "-o", child]
    if os.name == "nt":
        flags.append("-municode")
    record, _, err = execution.execute(flags, work / "logs" / "child-build", work, os.environ, {
        "ZIG_GLOBAL_CACHE_DIR": str(cache / "global"), "ZIG_LOCAL_CACHE_DIR": str(cache / "local")}, timeout)
    require(driver.completed(record) and child.is_file(), "child build: " + repr(err[:300]))
    return child, record


def check_posix_group_setup(zig, work, out, timeout, evidence):
    probe = work / "group-setup"
    build, _, err = execution.execute(
        [zig, "cc", "-std=c17", "-O2", "-pthread", "-I", ROOT / "compiler/runtime",
         SUITE / "posix_group_setup.c", "-o", probe], out / "build", work, os.environ, {}, timeout)
    evidence["build"] = build
    require(driver.completed(build), f"group probe build: {err[:300]!r}")
    for mode in ("normal", "deny"):
        cwd = work / ("group-setup-" + mode)
        cwd.mkdir()
        command, stdout, trace = execution.execute([probe, mode], out / mode, cwd, os.environ, {}, timeout)
        row = evidence[mode] = {"command": command}
        require(driver.completed(command), f"group setup {mode}: exit={command['exit_code']} stderr={trace[:300]!r}")
        outcome = json.loads(stdout)
        target_stdout = (cwd / "target.stdout").read_bytes()
        target = json.loads(target_stdout) if target_stdout else None
        row.update(run_with=outcome, parent_setpgid_calls=trace.splitlines().count(b"parent"),
                   child_setpgid_calls=trace.splitlines().count(b"child"), target_executed=target is not None,
                   target_identity=target)
        require(trace == b"child\n", f"group setup {mode}: unexpected setpgid callers {trace!r}")
        if mode == "normal":
            require(outcome == {"result": 0, "errno": 0, "exit": 0, "signal": 0, "timed_out": False}
                    and target and target["pid"] > 0 and target["pgid"] == target["pid"],
                    f"target did not run as group leader: {outcome}, {target}")
        else:
            require(outcome["result"] == 2 and outcome["errno"] == errno.EPERM and target is None,
                    f"setpgid refusal did not prevent execution: {outcome}, {target}")
        row["passed"] = True
    evidence["passed"] = True


def run_scenario(case, parent, child, cwd, log, timeout, row):
    cwd.mkdir(parents=True)
    # The parent's own environment carries values the child must never inherit.
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(cwd), "YAVO_HOME": str(cwd / "unused-home")}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
    rec, out, err = execution.execute([parent, child, case["scenario"]], log, cwd, {}, env, timeout)
    row["command"] = rec
    require(not rec["timed_out"] and not rec["launch_error"], "timeout or launch failure")
    require(rec["exit_code"] == 0, f"exit {rec['exit_code']}; stderr={err[:300]!r}")
    require(err == b"", f"stderr {err[:300]!r}")
    require(out == case["stdout"].encode("utf-8"), f"stdout {out[:600]!r}")
    files = sorted(diagnostics.inventory(cwd))
    require(files == case["files"], "files " + repr(files))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--candidate", type=Path, help="one compiler; preliminary result only")
    modes.add_argument("--bootstrap-output", type=Path)
    modes.add_argument("--check-contract", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-process")
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args()
    manifest = load_contract()
    applicable = [c for c in manifest["scenarios"] if PLATFORM in c["platforms"]]
    if args.check_contract:
        print(f"process87 contract: {len(manifest['scenarios'])} scenarios, {len(manifest['rejects'])} rejects; "
              f"{len(applicable)} apply to {PLATFORM}")
        return 0
    out = args.output.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    report = {"schema": "yavo-process87-result/1", "status": "running", "host": driver.host_key(),
              "platform": PLATFORM, "cases": []}
    bound = {}
    try:
        version = driver.lock_version()
        for path in [SUITE / "cases.json", SUITE / "parent.yv", SUITE / "child.c", ROOT / "compiler/runtime/yavo_rt.h",
                     ROOT / "compiler/toolchain.lock", Path(__file__),
                     *sorted((SUITE / "reject").glob("*.yv"))]:
            driver.bind(bound, path)
        if args.candidate:
            drivers = [("candidate", args.candidate.resolve())]
            zig = driver.installed_zig(version)
        else:
            drivers, report["bootstrap"] = driver.bootstrap_drivers(args.bootstrap_output, bound)
            zig = Path(report["bootstrap"]["zig"]["path"])
        require(zig.is_file() and zig.parent.name == "zig-" + driver.host_key() + "-" + version, "locked host Zig")
        report["drivers"] = [{"id": label, **driver.bind(bound, binary)} for label, binary in drivers]
        with tempfile.TemporaryDirectory(prefix="yavo-process-") as temp:
            work = Path(temp)
            cache = work / "zig-cache"
            child, report["child_build"] = build_child(zig, work, cache, args.timeout)
            if os.name == "posix":
                driver.bind(bound, SUITE / "posix_group_setup.c")
                report["posix_group_setup"] = {}
                check_posix_group_setup(zig, work, out / "logs" / "group-setup", args.timeout, report["posix_group_setup"])
            generated = {}
            for label, binary in drivers:
                source_dir = work / label / "source"
                source_dir.mkdir(parents=True)
                shutil.copyfile(SUITE / "parent.yv", source_dir / "parent.yv")
                emitted = source_dir / "parent.c"
                rec, _, err = execution.execute([binary, "emit-c", "parent.yv", "-o", "parent.c"],
                                                out / "logs" / label / "emit", source_dir, os.environ, {}, args.timeout)
                require(driver.completed(rec) and emitted.is_file(), label + " emit-c: " + repr(err[:300]))
                generated[label] = emitted.read_bytes()
                for mode in manifest["modes"]:
                    parent = work / label / ("parent-" + mode + driver.EXE)
                    flags = ["--release"] if mode == "release" else []
                    rec, _, err = execution.execute([binary, "build", "parent.yv", *flags, "-o", parent],
                                                    out / "logs" / label / ("build-" + mode), source_dir, os.environ,
                                                    {"YAVO_ALLOC_CHECK": "1"}, args.timeout)
                    require(driver.completed(rec) and parent.is_file(), f"{label} {mode} build: {err[:300]!r}")
                    for case in applicable:
                        row = {"id": case["id"], "driver": label, "mode": mode, "passed": False}
                        try:
                            run_scenario(case, parent, child, work / label / mode / case["id"],
                                         out / "commands" / label / mode / case["id"], args.timeout, row)
                            row["passed"] = True
                        except Exception as error:
                            row["error"] = repr(error)
                        report["cases"].append(row)
                        print(f"{label}/{mode}/{case['id']}: " + ("PASS" if row["passed"] else row["error"]), flush=True)
                for case in manifest["rejects"]:
                    row = {"id": case["id"], "driver": label, "mode": "check", "passed": False}
                    try:
                        rec, stdout, stderr = execution.execute([binary, "check", case["file"]],
                                                                out / "commands" / label / "check" / case["id"],
                                                                SUITE / "reject", os.environ, {}, args.timeout)
                        row["command"] = rec
                        first = stderr.split(b"\n", 1)[0].decode("utf-8", "replace")
                        require(rec["exit_code"] == 1 and stdout == b"", f"exit {rec['exit_code']}")
                        require(first == case["first_line"], "first diagnostic " + repr(first))
                        row["passed"] = True
                    except Exception as error:
                        row["error"] = repr(error)
                    report["cases"].append(row)
                    print(f"{label}/check/{case['id']}: " + ("PASS" if row["passed"] else row["error"]), flush=True)
            if len(generated) == 2:
                report["generated_c_identical"] = len(set(generated.values())) == 1
                require(report["generated_c_identical"], "stage1 and stage2 emit different C for parent.yv")
        require(all(execution.digest(path) == sha for path, sha in bound.items()), "bound input changed")
        expected = (len(applicable) * len(manifest["modes"]) + len(manifest["rejects"])) * len(drivers)
        report["case_count"] = len(report["cases"])
        report["passed"] = sum(r["passed"] for r in report["cases"])
        report["failed"] = report["case_count"] - report["passed"]
        require(report["case_count"] == expected and not report["failed"], "failed or missing cases")
        report["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as error:
        report.update(status="failed", error=repr(error))
        print("FAIL: " + repr(error), flush=True)
    finally:
        report["input_identities"] = bound
        driver.save(out / "receipt.json", report)
    print(f"process87: {report.get('passed', 0)}/{report.get('case_count', 0)} {report['status']}")
    return 0 if report["status"] in ("preliminary_passed", "passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

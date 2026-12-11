#!/usr/bin/env python3
"""Preserve the historical five-workload, six-target Release matrix without Rust."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import core_environment
import csv_support as support
import selfhost_buildtarget as target
import selfhost_driver as driver

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "selfhost/tests/targets104"
MANIFEST_SHA256 = "8e6a995cb1de913d81a53e4bd096a67cd3d156f8f9ad256f2c7e2f3266439290"
REVISION = "82ed3252026e240abb584697727308b5bb95c954"
WORKLOADS = ["arith", "collection_returns", "modules_basic", "modules_arena", "arena"]
SCHEMA = "yavo-target-retirement-acceptance/1"
OVERRIDE_ERROR = b"YAVO_CC overrides are not supported by the locked selfhost driver\n"
PROBE = ROOT / "selfhost/tests/driver49/native_probe.c"


def require(condition, message):
    if not condition:
        raise ValueError("target retirement: " + str(message))


def load_contract():
    raw = (FIXTURES / "manifest.json").read_bytes()
    require(support.sha(raw) == MANIFEST_SHA256, "frozen manifest identity")
    contract = json.loads(raw)
    require(contract["schema"] == "yavo-target-retirement-contract/1"
            and contract["origin_revision"] == REVISION
            and contract["targets"] == list(target.TARGETS)
            and [row["id"] for row in contract["workloads"]] == WORKLOADS,
            "frozen workload and target inventory")
    paths = []
    for row in contract["workloads"]:
        for item in row["files"]:
            copied, original = FIXTURES / item["path"], ROOT / item["source"]
            require(copied.is_file() and not copied.is_symlink()
                    and copied.stat().st_size == item["bytes"]
                    and support.digest(copied) == item["sha256"], "frozen source " + item["path"])
            require(original.is_file() and not original.is_symlink()
                    and original.read_bytes() == copied.read_bytes(), "retained original " + item["source"])
            require(copied.parent == FIXTURES / row["id"], "source layout")
            paths.append(copied)
        entry = FIXTURES / row["id"] / row["entry"]
        lines = entry.read_text(encoding="utf-8").splitlines()
        start = lines.index("// expect-stdout:") + 1
        stdout = []
        for line in lines[start:]:
            if not line.startswith("// | "):
                break
            stdout.append(line[5:] + "\n")
        require(row["expected_stdout"] == "".join(stdout) and stdout
                and row["expected_stderr"] == "" and row["expected_exit"] == 0,
                "original stdout comment oracle " + row["id"])
    require(len(paths) == 10 and set(paths) == set(FIXTURES.rglob("*.yv")), "ten frozen source files")
    return contract


def gate_inputs(contract):
    paths = [FIXTURES / "manifest.json", PROBE,
             ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock"]
    paths += [ROOT / "tools/ci" / name for name in (
        "target_retirement.py", "target_retirement_receipt.py", "target_retirement_test.py",
        "selfhost_driver.py", "selfhost_buildtarget.py", "full_fixture_receipt.py",
        "csv_support.py", "windows_support.py", "core_environment.py",
        "package_test_summary.py", "test_summary_receipt.py", "test_summary.py")]
    paths += [p for row in contract["workloads"] for item in row["files"]
              for p in (FIXTURES / item["path"], ROOT / item["source"])]
    return {str(p.resolve()): support.digest(p) for p in paths}


def qualified_compiler(bootstrap_output, development_compiler, bound):
    environment = core_environment.inspect(ROOT, os.environ, require_source_free=True)
    if development_compiler is not None:
        binary = development_compiler.resolve()
        driver.bind(bound, binary)
        return binary, {"qualification": "unqualified-development", "formal_acceptance": False}, environment
    require(bootstrap_output is not None, "a full-fixtures bootstrap is required")
    stages, qualification = driver.bootstrap_drivers(bootstrap_output.resolve(), bound)
    require(qualification["reference_mode"] == "frozen-fixtures"
            and "full_fixtures" in qualification, "full-fixtures producer qualification")
    for _, binary in stages:
        driver.bind(bound, binary)
    return dict(stages)["stage2"], {"qualification": "full-fixtures", "formal_acceptance": True,
                                  "bootstrap": qualification}, environment


def overrides(directory, zig_home, caches):
    temporary = directory / "temporary"
    return {"YAVO_HOME": str(zig_home), "YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1",
            "YAVO_CACHE_DIR": str(directory / "program-cache"), "YAVO_NO_PCH": "1", "YAVO_CC": "",
            "ZIG_GLOBAL_CACHE_DIR": str(caches / "global"), "ZIG_LOCAL_CACHE_DIR": str(caches / "local"),
            "TMPDIR": str(temporary), "TEMP": str(temporary), "TMP": str(temporary)}


def prepare(row, directory, zig_home, caches):
    directory.mkdir(parents=True)
    snapshot = {}
    for item in row["files"]:
        path = directory / Path(item["path"]).name
        shutil.copyfile(FIXTURES / item["path"], path)
        snapshot[path.name] = support.identity(path)
    environment = driver.checked_environment(directory, zig_home, caches)
    require(environment == overrides(directory, zig_home, caches), "shared isolated environment contract")
    return snapshot, environment


def completed(record, out, err, stdout=b"", stderr=b"", code=0):
    return (type(record["exit_code"]) is int and record["exit_code"] == code
            and record["timed_out"] is False and record["launch_error"] is None
            and out == stdout and err == stderr)


def execute(work, label, argv, cwd, environment, timeout):
    return support.execute(argv, work / "commands" / label, cwd, os.environ, environment, timeout)


def inspect_case(row, directory, snapshot, products):
    require(snapshot == {Path(item["path"]).name: support.identity(directory / Path(item["path"]).name)
                         for item in row["files"]}, "input changed " + str(directory))
    failures, residual = driver.inspect_cleanup(directory, "clean")
    require(not failures, "temporary/cache cleanup " + repr(failures))
    expected = {Path(item["path"]).name for item in row["files"]}
    expected.update(["temporary", "temporary/neighbor.txt", "program-cache", *products])
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*")}
    require(actual == expected and all(not p.is_symlink() for p in directory.rglob("*")),
            "isolated file inventory " + str(directory) + ": " + repr(sorted(actual - expected)))
    return {"status": "passed", "residual": residual, "paths": sorted(actual)}


def build_argv(compiler, row, triple):
    argv = [compiler, "build", row["entry"], "--release", "--target", triple, "--emit-c", "program.c"]
    default_name = row["id"] == "arith" and triple == "x86_64-windows-gnu"
    basename = "run_arith.exe" if default_name else "program" + (".exe" if "-windows-" in triple else "")
    if not default_name:
        argv += ["-o", basename]
    return argv, basename, default_name


def produce(report, compiler, contract, zig, version, work, timeout):
    host = driver.host_key()
    home = zig.parents[2]
    caches = work / "empty-caches"
    caches.mkdir()
    record, out, err = execute(work, "zig-version", [zig, "version"], ROOT, {}, timeout)
    require(completed(record, out, err, (version + "\n").encode()), "locked Zig version")
    report["toolchain"]["version_command"] = record
    report["header_controls"] = target.header_controls()
    report["exports"], report["builds"] = [], []
    for row in contract["workloads"]:
        directory = work / "exports" / row["id"]
        snapshot, env = prepare(row, directory, home, caches)
        env = {**env, "PATH": ""}
        record, out, err = execute(work, row["id"] + "-emit", [compiler, "emit-c", row["entry"], "-o", "program.c"],
                                   directory, env, timeout)
        require(completed(record, out, err), row["id"] + " independent C export")
        baseline = directory / "program.c"
        require(baseline.is_file() and baseline.stat().st_size > 0, "standalone C missing")
        report["exports"].append({"id": row["id"], "command": record, "source_snapshot": snapshot,
                                  "generated_c": support.identity(baseline),
                                  "cleanup": inspect_case(row, directory, snapshot, ["program.c"])})
        for triple in contract["targets"]:
            label = row["id"] + "-" + triple
            directory = work / "products" / row["id"] / triple
            snapshot, env = prepare(row, directory, home, caches)
            argv, basename, default_name = build_argv(compiler, row, triple)
            record, out, err = execute(work, label + "-build", argv, directory, env, timeout)
            require(completed(record, out, err), label + " Release build: " + err.decode("utf-8", "replace"))
            binary, emitted = directory / basename, directory / "program.c"
            require(emitted.read_bytes() == baseline.read_bytes(), label + " target-independent C")
            header = target.executable_header(binary.read_bytes(), triple)
            evidence = {"id": row["id"], "target": triple, "mode": "release", "producer": "stage2",
                        "command": record, "source_snapshot": snapshot, "generated_c": support.identity(emitted),
                        "binary": support.identity(binary), "header": header, "default_output": default_name}
            if target.target_matches(triple, host):
                ran, stdout, stderr = execute(work, label + "-run", [binary], directory, env, timeout)
                evidence["run"] = ran
                require(completed(ran, stdout, stderr, row["expected_stdout"].encode()), label + " host Release output")
            evidence["cleanup"] = inspect_case(row, directory, snapshot, [basename, "program.c"])
            report["builds"].append(evidence)
            print(json.dumps({"completed": len(report["builds"]), "expected": 30,
                              "workload": row["id"], "target": triple}), flush=True)

    row = contract["workloads"][0]
    triple, = [t for t in contract["targets"] if target.target_matches(t, host)]
    directory = work / "host-run"
    snapshot, env = prepare(row, directory, home, caches)
    record, out, err = execute(work, "arith-explicit-target-run", [compiler, "run", row["entry"], "--target", triple],
                               directory, env, timeout)
    require(completed(record, out, err, row["expected_stdout"].encode()), "original arithmetic host run")
    report["explicit_target_run"] = {"id": "arith", "target": triple, "mode": "debug", "command": record,
                                      "source_snapshot": snapshot, "cleanup": inspect_case(row, directory, snapshot, [])}

    probe_home = work / "override-home"
    probe = probe_home / "toolchains" / ("zig-" + host + "-" + version) / ("zig" + driver.EXE)
    probe.parent.mkdir(parents=True)
    probe_source = work / "native_probe.c"
    shutil.copyfile(PROBE, probe_source)
    env = {"ZIG_GLOBAL_CACHE_DIR": str(caches / "global"), "ZIG_LOCAL_CACHE_DIR": str(caches / "local")}
    probe_args = [zig, "cc", "-std=c17", "-O2", probe_source, "-o", probe]
    if host.endswith("-windows"):
        probe_args += ["-municode", "-s"]
    record, out, err = execute(work, "backend-probe-build", probe_args, work, env, timeout)
    require(completed(record, out, err), "native backend witness build")
    report["override_control"] = {"probe_build": record, "probe": support.identity(probe),
                                  "source": support.identity(PROBE), "compiled_source": support.identity(probe_source)}
    directory = work / "probe-control"
    directory.mkdir()
    record, out, err = execute(work, "backend-probe-positive", [probe, "cc", "positive-control"], directory,
                               {"YAVO_DRIVER_PROBE_MODE": "control"}, timeout)
    marker = directory / "backend-argv.bin"
    require(completed(record, out, err) and driver.read_probe_arguments(marker) == [str(probe), "cc", "positive-control"],
            "positive backend invocation witness")
    report["override_control"].update(positive_command=record, positive_marker=support.identity(marker))
    directory = work / "override-rejection"
    snapshot, env = prepare(row, directory, probe_home, caches)
    env.update(YAVO_CC="cc", YAVO_DRIVER_PROBE_MODE="control")
    record, out, err = execute(work, "explicit-target-override-rejection",
                               [compiler, "build", row["entry"], "--target", "x86_64-linux-musl", "-o", "unused"],
                               directory, env, timeout)
    require(completed(record, out, err, stderr=OVERRIDE_ERROR, code=3), "explicit-target YAVO_CC rejection")
    report["override_control"].update(command=record, source_snapshot=snapshot,
                                      cleanup=inspect_case(row, directory, snapshot, []))
    report["counts"] = {"release_builds": 30, "original_host_release_runs": 4,
                        "added_arithmetic_host_release_runs": 1, "explicit_target_debug_runs": 1,
                        "explicit_target_cc_override_rejections": 1, "independent_c_exports": 5,
                        "command_records": 45}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--bootstrap-output", type=Path)
    source.add_argument("--development-compiler", type=Path,
                        help="unqualified local probe only; cannot produce formal acceptance")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/target-retirement")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--check-contract", action="store_true")
    args = parser.parse_args()
    contract = load_contract()
    if args.check_contract:
        print(json.dumps({"status": "passed", "workloads": 5, "source_files": 10,
                          "targets": contract["targets"], "header_controls": target.header_controls(),
                          "manifest_sha256": MANIFEST_SHA256}))
        return 0
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    report = {"schema": SCHEMA, "status": "failed", "work": str(work), "host": driver.host_key(),
              "manifest_sha256": MANIFEST_SHA256, "reference_mode": "frozen-fixtures", "producer": "stage2",
              "diagnostic_disposition": contract["diagnostic_disposition"]}
    try:
        bound = gate_inputs(contract)
        compiler, qualification, environment = qualified_compiler(args.bootstrap_output, args.development_compiler, bound)
        report.update(qualification, compiler=support.identity(compiler), source_free_before=environment)
        zig, version, archive_lock = support.locked_zig()
        if report["formal_acceptance"]:
            require(str(zig) == qualification["bootstrap"]["zig"]["path"]
                    and support.digest(zig) == qualification["bootstrap"]["zig"]["sha256"], "qualified Zig binary")
        report["toolchain"] = {"executable": driver.bind(bound, zig), "version": version,
                               "locked_archive": archive_lock, "lock": support.identity(ROOT / "compiler/toolchain.lock")}
        report["contract"] = contract
        produce(report, compiler, contract, zig, version, work, args.timeout)
        report["source_free_after"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
        require(report["source_free_after"] == environment, "source-free environment changed")
        require(all(Path(p).is_file() and support.digest(p) == sha for p, sha in bound.items()), "bound inputs changed")
        report["bound_inputs"] = bound
        report["status"] = "passed" if report["formal_acceptance"] else "development-passed"
    except (OSError, KeyError, ValueError, TypeError) as error:
        report["error"] = str(error)
    support.save(work / "receipt.json", report)
    support.save(output / "receipt.json", report)
    print(json.dumps({k: report[k] for k in ("status", "host", "work", "counts", "error", "formal_acceptance") if k in report}), flush=True)
    return 0 if report["status"] in ("passed", "development-passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

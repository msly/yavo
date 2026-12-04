#!/usr/bin/env python3
"""Qualify native build with an exclusive persistent C export on both bootstrap producers."""
from __future__ import annotations

import argparse
import copy
from collections import Counter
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
import selfhost_driveremit as previous

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "selfhost/tests/buildemit83"
EXE = driver.EXE
PLATFORMS = {"linux", "darwin", "win32"}
CAPTURE = "backend-input.c"
MARKER = "backend-private.marker"
ERRORS = {
    "built": (0, ""),
    "read": (3, "cannot read input"),
    "source_guard": (2, "refusing to overwrite a source file"),
    "inspect_source": (3, "cannot inspect output/source identity"),
    "conflict": (2, "refusing to use the same file for C and executable output"),
    "pdb_conflict": (2, "refusing to use the same file for C and debug symbols"),
    "program_pdb_conflict": (2, "refusing to use the same file for executable and debug symbols"),
    "export_io": (3, "cannot write output"),
    "override": (3, "YAVO_CC overrides are not supported by the locked selfhost driver"),
    "temp_failure": (3, "cannot create temporary directory"),
    "backend_error": (4, "C toolchain failed (status 23)"),
}


def require(test, label):
    if not test:
        raise ValueError(label)


def contract(bound):
    old, oracle, sources = previous.load_contract(bound)
    freeze = json.loads((SUITE / "freeze.json").read_bytes())
    require(freeze["schema"] == "yavo-buildemit83-freeze/1" and freeze["independent_expectations"], "unknown freeze")
    driver.bind(bound, SUITE / "freeze.json")
    for name, sha in freeze["sha256"].items():
        path = (ROOT / name).resolve()
        require(path.is_relative_to(ROOT) and driver.bind(bound, path)["sha256"] == sha, "frozen input: " + name)
    m = json.loads((SUITE / "cases.json").read_bytes())
    require(m["schema"] == "yavo-buildemit83-cases/1" and m["baseline"] == freeze["baseline"]
            and len({c["id"] for c in m["cases"]}) == len(m["cases"]) == freeze["cases"] == 60, "case inventory")
    require({platform: sum(platform in c.get("platforms", PLATFORMS) for c in m["cases"]) for platform in PLATFORMS}
            == m["applicable"] == freeze["applicable"] == dict.fromkeys(PLATFORMS, 50), "platform inventory")
    for name, product in m["source_products"].items():
        require(old["products"][name] == product, "independent standalone C: " + name)
    for case in m["cases"]:
        require(case.get("source", m["default_source"]) in sources, "invalid case source")
    snapshots = {c["id"]: c for c in old["cases"] if c.get("post_mutation_c")}
    return m, oracle, sources, snapshots


def check_streams(case, source, oracle, record, stdout, stderr, program_spelling, backend_path):
    outcome = case["expected"]
    has_json = case.get("json", True) and outcome not in ("usage", "read")
    if outcome == "usage":
        require(driver.completed(record, 2) and not stdout and stderr.startswith(
            case["diagnostic"].encode() + b"\nusage:") and stderr.endswith(b"\n"), "usage/status streams")
        return
    if outcome == "frontend":
        status = 1
        message = b"" if has_json else oracle.legacy(source)["stderr"].encode()
    else:
        if outcome == "launch":
            status = 3
            # The driver combines a native home spelling with forward slashes.
            prefix = b"cannot start pinned C toolchain: "
            require(stderr.startswith(prefix) and stderr.endswith(b"\n")
                    and Path(os.fsdecode(stderr[len(prefix):-1])) == backend_path, "backend launch path")
            message = stderr
        else:
            if outcome == "replace":
                status, diagnostic = 4, "C toolchain failed: cannot replace output: " + program_spelling
            else:
                status, diagnostic = ERRORS[outcome]
            message = (diagnostic + "\n").encode() if diagnostic else b""
    require(driver.completed(record, status) and stderr == message,
            f"{outcome} status/stderr: {record['exit_code']}, {stderr[:300]!r}")
    if has_json:
        failures = oracle.check_output({"exit": status, "document": previous.document(source, oracle)}, stdout, b"", status)
        require(not failures, "JSON: " + repr(failures))
    else:
        require(not stdout, "unexpected stdout")


def oracle_controls(oracle, sources):
    source = sources["success_bfs_diamond"]
    document = previous.document(source, oracle)
    code = {"exit_code": 3, "launch_error": None, "timed_out": False}
    def encoded(obj):
        return json.dumps(obj, ensure_ascii=False).encode() + b"\n"
    changed = copy.deepcopy(document)
    changed["sources"][1]["sha256"] = "0" * 64
    expected = encoded(document)
    error = b"cannot write output\n"
    rows = [("valid_after_frontend", code, expected, error, True),
            ("wrong_exit", {**code, "exit_code": 0}, expected, error, False),
            ("lost_diagnostic", code, expected, b"", False),
            ("lost_frontend", code, b"", error, False),
            ("wrong_graph", code, encoded(changed), error, False),
            ("extra_output", code, expected + b"extra", error, False)]
    for name, record, stdout, stderr, accept in rows:
        try:
            check_streams({"expected": "export_io"}, source, oracle, record, stdout, stderr, "program", None)
            result = True
        except ValueError:
            result = False
        require(result == accept, "oracle control: " + name)
    return [r[0] for r in rows]


def build_case(case, m, sources, oracle, snapshots, compiler, cwd, logs, zig_home, trap_home, caches, timeout):
    source_name = case.get("source", m["default_source"])
    source = copy.copy(sources[source_name])
    cwd.mkdir(parents=True)
    for name, data in source["data"].items():
        file = cwd / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
    spelling = oracle.spelling(source)
    default = Path(source["input"]).stem + EXE
    program_name = case.get("program", m["default_program"]).replace("@default", default).replace("@exe", EXE)
    c_name = case.get("c", m["default_c"]).replace("@exe", EXE)
    substitutions = {"@in": spelling, "@program": program_name, "@c": c_name}
    def expand(arg):
        return substitutions.get(arg, arg)
    program, export = cwd / program_name, cwd / c_name
    default_args = [s for s in m["default_argv"] if s != "--json" or case.get("json", True)]
    args = [expand(a) for a in case.get("args", default_args)]
    outcome = case["expected"]
    effect = case.get("effect", "exported" if outcome == "built" else "none")
    env = driver.checked_environment(cwd, zig_home if outcome == "built" else trap_home, caches)
    if outcome == "override":
        env["YAVO_CC"] = "not-permitted"
    if outcome == "launch":
        env["YAVO_HOME"] = str(cwd / "absent-home")
    if outcome == "temp_failure":
        tmp = str(cwd / "absent-temporary" / "tmp")
        env.update(TMPDIR=tmp, TMP=tmp, TEMP=tmp)
    if case.get("partial"):
        env["YAVO_BUILDEMIT_PARTIAL"] = "yes"
    for operation, name, *other in case.get("setup", []):
        path = cwd / expand(name)
        if operation == "file":
            path.write_bytes(driver.OLD_OUTPUT)
        elif operation == "mkdir":
            path.mkdir()
        elif operation == "hardlink":
            os.link(cwd / expand(other[0]), path)
        elif operation in ("symlink", "symlink_dir"):
            path.symlink_to(expand(other[0]), target_is_directory=operation == "symlink_dir")
        else:
            raise ValueError("unknown fixture setup: " + operation)

    record = {"id": case["id"], "kind": case["kind"], "expected": outcome, "commands": {}}
    def run(label, argv, overrides=None):
        result = execution.execute(argv, logs / label, cwd, os.environ, overrides or env, timeout)
        record["commands"][label] = result[0]
        require(not result[0]["timed_out"] and not result[0]["launch_error"], label + " launch/timeout")
        return result
    def standalone(label, wanted):
        path = logs / (label + ".c")
        result, out, err = run(label, [compiler, "emit-c", spelling, "-o", path])
        require(driver.completed(result) and not out and not err, label + " standalone")
        data = path.read_bytes()
        record[label] = previous.sha_size(data)
        require(record[label] == wanted, label + " frozen C identity")
        return data

    logs.mkdir(parents=True)
    original = standalone("original", m["source_products"][source_name]) if effect != "none" else None
    if "barrier" in case:
        source["setup"] = snapshots[case["barrier"]]["setup"]
    before = diagnostics.inventory(cwd)
    barrier = diagnostics.SnapshotBarrier(source, cwd, previous.SnapshotData)
    try:
        barrier.start()
        result, out, err = run("test", [compiler, *args])
    finally:
        snapshot = barrier.finish()
        barrier.archive_regular_file()
    expected = copy.deepcopy(before)
    record["snapshot"] = snapshot
    require(not snapshot["errors"], "snapshot barrier: " + repr(snapshot["errors"]))
    for mutation in snapshot["mutations"]:
        expected[mutation["path"]] = {"kind": "file", "bytes": mutation["bytes_after"],
                                      "sha256": mutation["sha256_after"]}
    backend = Path(env["YAVO_HOME"]) / "toolchains" / ("zig-" + driver.host_key() + "-" + driver.lock_version()) / ("zig" + EXE)
    check_streams(case, source, oracle, result, out, err, program_name, backend)

    def observed(path, data):
        require(path.is_file() and not path.is_symlink() and path.read_bytes() == data, "file content: " + str(path))
        expected[path.relative_to(cwd).as_posix()] = {"kind": "file", **previous.sha_size(data)}

    if original is not None:
        observed(export, original)
        record["export"] = previous.sha_size(original)
    if case.get("alias_after"):
        require(os.path.samefile(export, program), "late native alias lost export")
    if case.get("alias_pdb_after"):
        require(os.path.samefile(export, program.with_suffix(".pdb")), "late PDB alias lost export")
    if effect == "captured":
        observed(cwd / CAPTURE, original)
        observed(cwd / MARKER, b"1")
        record["private_backend_c"] = previous.sha_size((cwd / CAPTURE).read_bytes())
    if "barrier" in case:
        changed = standalone("mutated", snapshots[case["barrier"]]["post_mutation_c"])
        require(changed != original, "mutation did not distinguish the C snapshots")
    if case.get("program_effect") == "removed":
        del expected[program.relative_to(cwd).as_posix()]
    if case.get("program_effect") == "partial":
        observed(program, b"partial\n")
    if outcome == "built":
        program_data = program.read_bytes()
        require(program_data and program_data != original, "missing native output")
        if os.name == "nt":
            require(program_data.startswith(b"MZ"), "native output has no PE header")
        observed(program, program_data)
        record["binary"] = previous.sha_size(program_data)
        child, child_out, child_err = run("program", [program])
        require(driver.completed(child) and child_out == case["program_stdout"].encode() and not child_err,
                "real executable stdout/stderr/status")
        if os.name == "nt" and "--release" not in args:
            symbols = program.with_suffix(".pdb")
            symbol_data = symbols.read_bytes()
            require(symbol_data.startswith(b"Microsoft C/C++ MSF"), "Debug PDB signature")
            observed(symbols, symbol_data)
            record["pdb"] = previous.sha_size(symbol_data)
    for operation, name, *other in case.get("setup", []):
        if operation == "hardlink":
            require(os.path.samefile(cwd / expand(name), cwd / expand(other[0])), "hardlink identity changed")
    actual = diagnostics.inventory(cwd)
    differences = [k for k in sorted(actual.keys() | expected.keys()) if actual.get(k) != expected.get(k)]
    require(not differences, "filesystem changes: " + repr(differences))
    if case.get("retry"):
        # Save the first backend's evidence in a different directory so even an
        # identical repeated call to the probe leaves a newly observable marker.
        for name in (CAPTURE, MARKER):
            if (cwd / name).is_file():
                (cwd / name).rename(logs / name)
        inventory = diagnostics.inventory(cwd)
        retry = run("retry", [compiler, *args], {**env, "YAVO_HOME": str(trap_home)})
        check_streams({**case, "expected": "export_io"}, source, oracle, *retry, program_name, backend)
        require(diagnostics.inventory(cwd) == inventory, "retry altered outputs or invoked the backend")
        record["retry_preserved_outputs"] = True
    for path in cwd.rglob("*"):
        if path.is_symlink():
            record.setdefault("archived_links", {})[path.relative_to(cwd).as_posix()] = os.readlink(path)
            path.unlink()
    record["passed"] = True
    return record


def sidefile_controls(compiler, work, zig_home, caches, timeout):
    results = {}
    for mode in ("debug", "release"):
        cwd = work / "sidefiles" / mode
        cwd.mkdir(parents=True)
        (cwd / "sample.yv").write_text("fn main() {}\n", encoding="utf-8")
        env = driver.checked_environment(cwd, zig_home, caches)
        before = diagnostics.inventory(cwd)
        program = "sample" + EXE
        args = [compiler, "build", "sample.yv", "-o", program]
        if mode == "release":
            args.append("--release")
        cmd, out, err = execution.execute(args, work / "commands" / ("sidefiles-" + mode),
                                          cwd, os.environ, env, timeout)
        require(driver.completed(cmd) and not out and not err, "plain native " + mode)
        after = diagnostics.inventory(cwd)
        files = {p: v for p, v in after.items() if p not in before}
        expected = {program, "sample.pdb"} if mode == "debug" and os.name == "nt" else {program}
        require(set(files) == expected and all(after.get(p) == v for p, v in before.items()),
                "plain native sidefiles " + mode + ": " + repr(sorted(files)))
        results[mode] = {"command": cmd, "files": files}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--candidate", type=Path)
    modes.add_argument("--bootstrap-output", type=Path)
    modes.add_argument("--check-contract", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-buildemit")
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()
    bound = {}
    manifest, oracle, sources, snapshots = contract(bound)
    controls = oracle_controls(oracle, sources)
    if args.check_contract:
        print(json.dumps({"status": "passed", "applicable": manifest["applicable"], "controls": controls}))
        return 0
    require(sys.platform in PLATFORMS and args.timeout > 0, "unsupported platform or timeout")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    report = {"schema": "yavo-selfhost-buildemit-acceptance/1", "status": "running",
              "formal": args.candidate is None, "platform": sys.platform, "work": str(work),
              "contract_controls": controls, "cases": []}
    def save():
        for directory in (work, output):
            driver.save(directory / "receipt.json", report)

    try:
        version = driver.lock_version()
        if args.candidate is None:
            drivers, bootstrap = driver.bootstrap_drivers(args.bootstrap_output or ROOT / "compiler/target/ci/selfhost",
                                                         bound)
            report["bootstrap"] = bootstrap
            zig = Path(bootstrap["zig"]["path"])
        else:
            drivers = [("candidate", args.candidate.resolve())]
            zig = driver.installed_zig(version)
        for name in (__file__, driver.__file__, previous.__file__, diagnostics.__file__, execution.__file__, zig):
            driver.bind(bound, name)
        require(zig.parent.name == "zig-" + driver.host_key() + "-" + version, "pinned toolchain layout")
        zig_home = zig.parent.parent.parent
        report["drivers"] = [{"id": label, **driver.bind(bound, path)} for label, path in drivers]
        selected = [c for c in manifest["cases"] if sys.platform in c.get("platforms", PLATFORMS)]
        report["applicable_cases_per_driver"] = len(selected)
        report["excluded"] = [c["id"] for c in manifest["cases"] if c not in selected]
        with tempfile.TemporaryDirectory(prefix="yavo-buildemit-cache-") as tmp:
            caches = Path(tmp)
            trap_home = work / "probe-home"
            probe = trap_home / "toolchains" / zig.parent.name / ("zig" + EXE)
            probe.parent.mkdir(parents=True)
            probe_args = [zig, "cc", "-std=c17", "-O2", "-s", SUITE / "backend_probe.c", "-o", probe]
            if os.name == "nt":
                probe_args.append("-municode")
            cmd, _, _ = execution.execute(probe_args, work / "commands/probe-build", work, os.environ,
                {"ZIG_GLOBAL_CACHE_DIR": str(caches / "global"), "ZIG_LOCAL_CACHE_DIR": str(caches / "local")}, args.timeout)
            require(driver.completed(cmd) and probe.is_file(), "build controlled backend")
            report["probe_build"] = cmd
            driver.bind(bound, probe)
            control = work / "yavo-selfhost-probe-control"
            control.mkdir()
            (control / "main.c").write_bytes(b"input probe\n")
            cmd, _, _ = execution.execute([probe, "cc", control / "main.c", "-o", control / "prog"],
                                          work / "commands/probe-control", control, os.environ,
                                          {"YAVO_BUILDEMIT_PARTIAL": "1"}, args.timeout)
            require(driver.completed(cmd, 23) and (control / CAPTURE).read_bytes() == b"input probe\n"
                    and (control / MARKER).read_bytes() == b"1" and (control / "prog").read_bytes() == b"partial\n",
                    "controlled backend positive")
            report["probe_control"] = cmd
            report["sidefile_controls"] = sidefile_controls(drivers[0][1], work, zig_home, caches, args.timeout)
            save()
            for label, compiler in drivers:
                for case in selected:
                    cwd = work / "cases" / label / case["id"]
                    logs = work / "commands" / label / case["id"]
                    try:
                        row = build_case(case, manifest, sources, oracle, snapshots, compiler,
                                         cwd, logs, zig_home, trap_home, caches, args.timeout)
                    except Exception as error:
                        row = {"id": case["id"], "kind": case["kind"], "passed": False, "error": repr(error)}
                    row["driver"] = label
                    report["cases"].append(row)
                    print(label + "/" + case["id"] + ": " + ("PASS" if row["passed"] else row["error"]), flush=True)
                save()
        require(all(execution.digest(path) == sha for path, sha in bound.items()), "bound input changed")
        report["case_count"] = len(report["cases"])
        report["passed"] = sum(row["passed"] for row in report["cases"])
        report["failed"] = report["case_count"] - report["passed"]
        report["kind_counts"] = dict(Counter(c["kind"] for c in report["cases"]))
        require(report["passed"] == report["case_count"] == len(drivers) * manifest["applicable"][sys.platform],
                "incomplete or failed formal inventory")
        report["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as error:
        report.update(status="failed", error=repr(error))
        print("FAIL: " + repr(error), flush=True)
    finally:
        report["input_identities"] = bound
        save()
    return 0 if report["status"] in ("passed", "preliminary_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

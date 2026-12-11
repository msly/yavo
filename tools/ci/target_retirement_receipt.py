#!/usr/bin/env python3
"""Replay target retirement from archived bytes; never execute a recorded product."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import target_retirement as gate
import test_summary_receipt as packaging


def require(condition, message):
    if not condition:
        raise ValueError("target retirement evidence: " + str(message))


class Evidence:
    def __init__(self, work):
        self.work = work
        self.commands = set()
        self.files = {work / "receipt.json"}

    def artifact(self, record, path, nonempty=True):
        require(path.is_file() and not path.is_symlink() and record == gate.support.identity(path)
                and (not nonempty or path.stat().st_size > 0), "artifact " + str(path))
        if path.is_relative_to(self.work):
            self.files.add(path)
        return path.read_bytes()

    def command(self, label, row, argv, cwd, environment, code=0, stdout=b"", stderr=b""):
        require(label not in self.commands, "duplicate command label " + label)
        self.commands.add(label)
        directory = self.work / "commands" / label
        log = directory / "command.json"
        require(row == json.loads(log.read_bytes()), label + " raw command log")
        self.files.add(log)
        require(row["argv"] == list(map(str, argv)) and row["cwd"] == str(cwd)
                and row["environment"] == environment and row["stdin"] == {"kind": "devnull"},
                label + " exact invocation and stdin")
        require(type(row["exit_code"]) is int and row["exit_code"] == code
                and row["timed_out"] is False and row["launch_error"] is None, label + " completion")
        out = self.artifact(row["stdout"], directory / "stdout.bin", False)
        err = self.artifact(row["stderr"], directory / "stderr.bin", False)
        require(out == stdout and err == stderr, label + " raw stdout/stderr")

    def case(self, workload, row, directory, products):
        expected = {Path(item["path"]).name: gate.support.identity(directory / Path(item["path"]).name)
                    for item in workload["files"]}
        require(row["source_snapshot"] == expected, "source identity inventory " + str(directory))
        for item in workload["files"]:
            path = directory / Path(item["path"]).name
            require(path.read_bytes() == (gate.FIXTURES / item["path"]).read_bytes(), "original source bytes " + str(path))
        cleanup = gate.inspect_case(workload, directory, row["source_snapshot"], products)
        require(row["cleanup"] == cleanup, "raw cleanup evidence " + str(directory))
        self.files.update(p for p in directory.rglob("*") if p.is_file())

    def finish(self):
        actual_commands = {p.name for p in (self.work / "commands").iterdir()}
        require(actual_commands == self.commands and len(self.commands) == 45, "complete raw command inventory")
        paths = [p for p in self.work.rglob("*") if "empty-caches" not in p.relative_to(self.work).parts]
        require(all(not p.is_symlink() and (p.is_file() or p.is_dir()) for p in paths), "regular evidence paths")
        require({p for p in paths if p.is_file()} == self.files, "complete raw file inventory")


def verify_work(report, work, compiler, contract, zig, version):
    """Pure byte replay; the caller separately qualifies compiler, source tree and package."""
    evidence = Evidence(work)
    host = gate.driver.host_key()
    require(report["host"] == host and host in ("x86_64-linux", "aarch64-linux", "x86_64-windows", "aarch64-windows",
                                               "x86_64-macos", "aarch64-macos"), "build host")
    home, caches = zig.parents[2], work / "empty-caches"
    evidence.command("zig-version", report["toolchain"]["version_command"], [zig, "version"], gate.ROOT,
                     {}, stdout=(version + "\n").encode())
    require(report["header_controls"] == gate.target.header_controls(), "existing executable header controls")
    require([r["id"] for r in report["exports"]] == gate.WORKLOADS, "five independent C exports")
    expected = [(r["id"], t) for r in contract["workloads"] for t in contract["targets"]]
    require([(r["id"], r["target"]) for r in report["builds"]] == expected, "complete ordered 5 by 6 matrix")
    baselines = {}
    for row, export in zip(contract["workloads"], report["exports"]):
        directory = work / "exports" / row["id"]
        env = {**gate.overrides(directory, home, caches), "PATH": ""}
        evidence.command(row["id"] + "-emit", export["command"],
                         [compiler, "emit-c", row["entry"], "-o", "program.c"], directory, env)
        baselines[row["id"]] = evidence.artifact(export["generated_c"], directory / "program.c")
        evidence.case(row, export, directory, ["program.c"])
    by_id = {r["id"]: r for r in contract["workloads"]}
    host_runs = 0
    for build in report["builds"]:
        row, triple = by_id[build["id"]], build["target"]
        label = row["id"] + "-" + triple
        directory = work / "products" / row["id"] / triple
        argv, basename, default_name = gate.build_argv(compiler, row, triple)
        require(build["mode"] == "release" and build["producer"] == "stage2"
                and build["default_output"] is default_name, label + " Release/default-name contract")
        env = gate.overrides(directory, home, caches)
        evidence.command(label + "-build", build["command"], argv, directory, env)
        require(evidence.artifact(build["generated_c"], directory / "program.c") == baselines[row["id"]],
                label + " independent emitted C comparison")
        product = evidence.artifact(build["binary"], directory / basename)
        require(build["header"] == gate.target.executable_header(product, triple), label + " executable header")
        if gate.target.target_matches(triple, host):
            evidence.command(label + "-run", build["run"], [directory / basename], directory, env,
                             stdout=row["expected_stdout"].encode())
            host_runs += 1
        else:
            require("run" not in build, label + " foreign product must not claim execution")
        evidence.case(row, build, directory, [basename, "program.c"])
    require(host_runs == 5, "five native Release executions including added arithmetic")

    row = contract["workloads"][0]
    triple, = [t for t in contract["targets"] if gate.target.target_matches(t, host)]
    run = report["explicit_target_run"]
    directory = work / "host-run"
    require(run["id"] == "arith" and run["target"] == triple and run["mode"] == "debug", "original target run mode")
    evidence.command("arith-explicit-target-run", run["command"], [compiler, "run", row["entry"], "--target", triple],
                     directory, gate.overrides(directory, home, caches), stdout=row["expected_stdout"].encode())
    evidence.case(row, run, directory, [])

    control = report["override_control"]
    probe_home = work / "override-home"
    probe = probe_home / "toolchains" / ("zig-" + host + "-" + version) / ("zig" + gate.driver.EXE)
    env = {"ZIG_GLOBAL_CACHE_DIR": str(caches / "global"), "ZIG_LOCAL_CACHE_DIR": str(caches / "local")}
    require(control["source"] == gate.support.identity(gate.PROBE), "backend witness original source")
    probe_source = work / "native_probe.c"
    require(evidence.artifact(control["compiled_source"], probe_source) == gate.PROBE.read_bytes(), "backend witness source bytes")
    probe_args = [zig, "cc", "-std=c17", "-O2", probe_source, "-o", probe]
    if host.endswith("-windows"):
        probe_args += ["-municode", "-s"]
    evidence.command("backend-probe-build", control["probe_build"], probe_args, work, env)
    evidence.artifact(control["probe"], probe)
    directory = work / "probe-control"
    evidence.command("backend-probe-positive", control["positive_command"], [probe, "cc", "positive-control"],
                     directory, {"YAVO_DRIVER_PROBE_MODE": "control"})
    marker = directory / "backend-argv.bin"
    evidence.artifact(control["positive_marker"], marker)
    require(gate.driver.read_probe_arguments(marker) == [str(probe), "cc", "positive-control"]
            and set(directory.iterdir()) == {marker}, "positive backend invocation witness bytes")
    directory = work / "override-rejection"
    env = {**gate.overrides(directory, probe_home, caches), "YAVO_CC": "cc", "YAVO_DRIVER_PROBE_MODE": "control"}
    evidence.command("explicit-target-override-rejection", control["command"],
                     [compiler, "build", row["entry"], "--target", "x86_64-linux-musl", "-o", "unused"],
                     directory, env, code=3, stderr=gate.OVERRIDE_ERROR)
    evidence.case(row, control, directory, [])
    counts = {"release_builds": 30, "original_host_release_runs": 4,
              "added_arithmetic_host_release_runs": 1, "explicit_target_debug_runs": 1,
              "explicit_target_cc_override_rejections": 1, "independent_c_exports": 5, "command_records": 45}
    require(report["counts"] == counts, "coverage counts")
    evidence.finish()
    return counts


def verify(output, bootstrap_output, archive, development_compiler=None):
    contract = gate.load_contract()
    bound = gate.gate_inputs(contract)
    compiler, qualification, environment = gate.qualified_compiler(bootstrap_output, development_compiler, bound)
    zig, version, archive_lock = gate.support.locked_zig()
    gate.driver.bind(bound, zig)
    report_path = output / "receipt.json"
    raw = report_path.read_bytes()
    report = json.loads(raw)
    require(report["schema"] == gate.SCHEMA and report["manifest_sha256"] == gate.MANIFEST_SHA256
            and report["contract"] == contract and report["reference_mode"] == "frozen-fixtures"
            and report["producer"] == "stage2" and report["diagnostic_disposition"] == contract["diagnostic_disposition"],
            "frozen acceptance contract")
    for key, value in qualification.items():
        require(report[key] == value, "producer qualification " + key)
    require(report["formal_acceptance"] is (development_compiler is None)
            and report["status"] == ("passed" if development_compiler is None else "development-passed"),
            "formal acceptance cannot use development compiler")
    require(report["source_free_before"] == report["source_free_after"] == environment,
            "actual source-free environment")
    require(report["compiler"] == gate.support.identity(compiler), "qualified compiler")
    toolchain = report["toolchain"]
    require(toolchain["executable"] == gate.support.identity(zig) and toolchain["version"] == version
            and toolchain["locked_archive"] == archive_lock
            and toolchain["lock"] == gate.support.identity(gate.ROOT / "compiler/toolchain.lock"), "locked toolchain")
    if report["formal_acceptance"]:
        require(str(zig) == qualification["bootstrap"]["zig"]["path"]
                and gate.support.digest(zig) == qualification["bootstrap"]["zig"]["sha256"], "qualified Zig")
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and (work / "receipt.json").read_bytes() == raw, "current acceptance attempt")
    counts = verify_work(report, work, compiler, contract, zig, version)
    require(report["bound_inputs"] == bound and all(gate.support.digest(p) == sha for p, sha in bound.items()),
            "current producer and checker input identities")
    package = packaging.verify_package(output, archive, prefix="target-retirement")
    return {"schema": "yavo-target-retirement-verification/1",
            "status": "passed" if report["formal_acceptance"] else "development-passed",
            "formal": report["formal_acceptance"], "reference_mode": report["reference_mode"],
            "bootstrap_receipt_sha256": qualification.get("bootstrap", {}).get("receipt_sha256"),
            "formal_acceptance": report["formal_acceptance"], "host": report["host"], "counts": counts,
            "manifest_sha256": gate.MANIFEST_SHA256, "receipt_sha256": gate.support.sha(raw), "package": package,
            "scope": "pure raw-command/source/C/executable-header/output/package replay; no product executed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bootstrap-output", type=Path)
    source.add_argument("--development-compiler", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    archive = args.archive.resolve()
    try:
        report = verify(args.output.resolve(), args.bootstrap_output, archive, args.development_compiler)
    except (OSError, KeyError, TypeError, ValueError) as error:
        report = {"schema": "yavo-target-retirement-verification/1", "status": "failed", "error": str(error)}
    gate.support.save(archive.with_suffix(archive.suffix + ".verification.json"), report)
    print(json.dumps(report))
    return 0 if report["status"] in ("passed", "development-passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

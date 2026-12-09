#!/usr/bin/env python3
"""Recheck actual standard-error products, raw I/O and portable evidence."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

import core_environment
import selfhost_errors as gate
from test_summary_receipt import verify_package

ROOT = gate.ROOT
ROLES = ("stage1", "stage2")
MODES = tuple(gate.FLAGS)


def require(condition, detail):
    if not condition:
        raise ValueError("standard-error evidence: " + str(detail))


def identity(path):
    return gate.execution.identity(path)


def artifact(row, path, bound):
    require(row == gate.bind(bound, path) and row["bytes"] > 0, str(path) + " identity")


def raw_command(directory, row, argv, cwd, overrides, exit_code=0, *, stdin=None, stdin_error=False):
    require(row == json.loads((directory / "command.json").read_bytes()), str(directory) + " raw command")
    require(row["argv"] == list(map(str, argv)) and row["cwd"] == str(Path(cwd).resolve())
            and row["environment"] == overrides, str(directory) + " invocation")
    code = row["exit_code"]
    require(type(code) is int and (code == exit_code if exit_code is not None else code > 0)
            and row["timed_out"] is False and row["launch_error"] is None, str(directory) + " completion")
    if stdin_error == "win32-pipe-write-end":
        require(row["stdin"] == {"kind": "win32-pipe-write-end", "api": "ReadFile",
                "reader_kept_open": True, "expected_error": 5,
                "native_precondition": {"success": False, "bytes_read": 0, "error": 5}},
                str(directory) + " native pipe fixture")
    elif stdin_error:
        path = directory / "stdin-directory"
        require(path.is_dir() and row["stdin"] == {"path": str(path), "kind": "directory-read-error"},
                str(directory) + " directory stdin")
    elif stdin is not None:
        path = directory / "stdin.bin"
        require(row["stdin"] == identity(path) and path.read_bytes() == stdin, str(directory) + " stdin bytes")
    else:
        require(row["stdin"] == {"kind": "devnull"}, str(directory) + " stdin")
    for stream in ("stdout", "stderr"):
        require(row[stream] == identity(directory / (stream + ".bin")), str(directory) + " " + stream)
    return (directory / "stdout.bin").read_bytes(), (directory / "stderr.bin").read_bytes()


def replay_case(row, case, directory, binary, oracle, overrides):
    before, inputs = directory / "before", directory / "inputs"
    require(gate.tree_snapshot(before) == case["files"], case["id"] + " input bytes")
    records = []
    for spelling, data in sorted(case["files"].items(), key=lambda item: (item[0].count("/"), item[0])):
        path = before / spelling
        records.append({"relative": spelling, "kind": "directory", "path": str(path)}
                       if data is None else {"relative": spelling, "kind": "file", **identity(path)})
    require(row["input_files"] == records and row["expected"] == case["expected"]
            and row["environment"] == case["environment"], case["id"] + " fixture recipe")
    out, err = raw_command(directory / "command", row["command"], [binary, case["mode"], *case["args"]],
                           inputs, overrides, case["expected"]["exit"], stdin=bytes.fromhex(case["stdin_hex"]),
                           stdin_error=case.get("stdin_error", False))
    after = gate.tree_snapshot(inputs)
    checks = oracle.compare(case["expected"], row["command"]["exit_code"], out, err, after)
    checks["completed"] = True
    require(row["files_after"] == after and row["checks"] == checks
            and all(checks.values()) and row["passed"] is True, case["id"] + " independent I/O result")


def replay_matrix(matrix, work, compilers, zig, source, cases, oracle, bound, *, windows=False):
    roles = tuple(compilers)
    require([row["producer"] for row in matrix["emissions"]] == list(roles), "C producer inventory")
    expected_builds = [(role, mode) for role in roles for mode in MODES]
    require([(row["producer"], row["mode"]) for row in matrix["builds"]] == expected_builds, "build inventory")
    expected_runs = [(role, mode, c["id"]) for role, mode in expected_builds for c in cases]
    require([(row["producer"], row["mode"], row["id"]) for row in matrix["runs"]] == expected_runs,
            "complete scenario inventory")
    suffix = "-windows55" if windows else ""
    emissions, binaries = {}, {}
    for row in matrix["emissions"]:
        role = row["producer"]
        directory = work / (role + suffix)
        generated = directory / "program.c"
        artifact(row["source"], generated, bound)
        argv = ([compilers[role], "check", source, "--emit-c", generated] if role == "stage0" else
                [compilers[role], "emit-c", source, "-o", generated])
        raw_command(work / "commands" / (role + suffix + "-emit"), row["command"],
                    argv, ROOT, {"PATH": ""})
        emissions[role] = row["source"]
    for row in matrix["builds"]:
        role, mode = row["producer"], row["mode"]
        directory = work / (role + suffix)
        binary = directory / ("errors-" + mode + gate.EXE)
        artifact(row["binary"], binary, bound)
        flags = gate.FLAGS[mode]
        require(row["passed"] is True and row["flags"] == flags and row["source"] == emissions[role],
                role + "/" + mode + " build evidence")
        raw_command(work / "commands" / (role + suffix + "-" + mode + "-build"), row["command"],
                    [zig, "cc", *flags, "-I", ROOT / "compiler/runtime", "-include",
                     gate.CONTROLS / "exit_check.h", directory / "program.c", "-o", binary], ROOT, {})
        binaries[role, mode] = binary
    for row, (role, mode, name) in zip(matrix["runs"], expected_runs):
        case = next(c for c in cases if c["id"] == name)
        replay_case(row, case, work / (role + suffix) / mode / name, binaries[role, mode], oracle, {})
    require(matrix["executions"] == matrix["passed"] == len(expected_runs) and matrix["failed"] == 0,
            "native execution totals")
    return emissions


def replay_cleanup(report, work, zig, bound):
    wanted = [(mode, name, code) for mode in MODES for name, code in (("clean", 2), ("leak", 102))]
    require([r["id"] for r in report["cleanup_controls"]] == [name + "-" + mode for mode, name, _ in wanted],
            "cleanup control inventory")
    for row, (mode, name, code) in zip(report["cleanup_controls"], wanted):
        source = gate.CONTROLS / ("cleanup_" + name + ".c")
        binary = work / ("cleanup-" + name + "-" + mode + gate.EXE)
        artifact(row["binary"], binary, bound)
        artifact(row["source"], source, bound)
        raw_command(work / "commands" / ("cleanup-build-" + name + "-" + mode), row["build"],
                    [zig, "cc", *gate.FLAGS[mode], "-I", ROOT / "compiler/runtime", "-include",
                     gate.CONTROLS / "exit_check.h", source, "-o", binary], ROOT, {})
        out, err = raw_command(work / "commands" / ("cleanup-run-" + name + "-" + mode),
                               row["run"], [binary], work, {}, code)
        require(row["passed"] is True and row["expected_exit"] == code and out == b""
                and (err == b"" if name == "clean" else b"heap block(s) still alive at exit" in err),
                name + " cleanup control")


def replay_windows_controls(record, cases, work, bound):
    path = Path(record["receipt"]["path"])
    require(path.parent.parent == work and path.name == "receipt.json", "native controls receipt location")
    artifact(record["receipt"], path, bound)
    evidence = json.loads(path.read_bytes())
    directory = path.parent
    require(record["status"] == evidence["status"] == "passed" and record["checks"] == 5
            and evidence["schema"] == "yavo-windows-native-controls/1" and evidence["platform"] == "win32",
            "native control receipt")
    controls = evidence["checks"]
    env_cases = [c for c in cases if c["mode"] == "env"]
    require([r["id"] for r in controls] == [c["id"] for c in env_cases] +
            ["inherited_write_pipe_read_error", "retained_child_peak_working_set"], "native control inventory")
    support = ROOT / "tools/ci/windows_support.py"
    for row, case in zip(controls, env_cases):
        name, recipe = next(iter(case["environment"].items()))
        raw = bytes.fromhex(recipe["utf16le_hex"])
        try:
            expected = {"utf16le_hex": raw.hex(), "utf8_hex": raw.decode("utf-16-le").encode("utf-8").hex(), "error": 0}
        except UnicodeDecodeError:
            expected = {"utf16le_hex": raw.hex(), "utf8_hex": None, "error": 1113}
        out, err = raw_command(directory / case["id"], row["command"],
                               [sys.executable, support, "--environment-probe", name], ROOT, {})
        require(row["passed"] is True and row["expected"] == expected and json.loads(out) == expected and not err,
                case["id"] + " native conversion")
    row = controls[3]
    out, err = raw_command(directory / "inherited-stdin", row["command"],
                           [sys.executable, support, "--stdin-probe"], ROOT, {}, stdin_error="win32-pipe-write-end")
    expected = {"success": False, "bytes_read": 0, "error": 5}
    require(row["passed"] is True and row["expected"] == expected and json.loads(out) == expected and not err,
            "native inherited pipe control")
    row = controls[4]
    require(len(row["commands"]) == 2, "native memory control inventory")
    # The raw command scripts are also part of the historical native-control contract.
    programs = [
        ("small", "import sys; sys.stdout.buffer.write(b'small\\n')", b"small\n"),
        ("allocated", "import sys; data=bytearray(64*1024*1024); data[::4096]=b'x'*(len(data)//4096); sys.stdout.buffer.write(b'allocated\\n')", b"allocated\n")]
    peaks = []
    for command, (name, program, expected) in zip(row["commands"], programs):
        out, err = raw_command(directory / ("memory-" + name), command,
                               [sys.executable, "-I", "-c", program], ROOT, {})
        require(out == expected and not err, name + " native memory control")
        peaks.append(command["peak_process_memory_bytes"])
    small, allocated = peaks
    require(row["passed"] is True and type(small) is int and type(allocated) is int
            and 0 < small < 64 * 1024 * 1024 <= allocated
            and allocated - small >= 48 * 1024 * 1024
            and row["small_child_peak_bytes"] == small and row["allocated_child_peak_bytes"] == allocated
            and row["parent_live_bytes"] == 128 * 1024 * 1024 and row["allocated_child_bytes"] == 64 * 1024 * 1024,
            "native memory control result")


def replay_sanitizers(result, work, emissions, cases, oracle, bound, required):
    if not required:
        require(result["status"] == "not_applicable" and result["mode"] == "off"
                and result["executions"] == 0 and not result["runs"], "non-Linux sanitizer boundary")
        return 0
    require(sys.platform == "linux" and result["status"] == "passed" and result["mode"] == "required"
            and result["producers"] == list(ROLES), "required Linux two-producer sanitizers")
    directory = work / "sanitizers"
    compiler = Path(result["compiler"]["path"])
    artifact({k: result["compiler"][k] for k in ("path", "bytes", "sha256")}, compiler, bound)
    overrides = {"ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:abort_on_error=0",
                 "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "LC_ALL": "C"}
    flags = gate.csv_sanitize.FLAGS
    require(result["flags"] == flags and result["environment_overrides"] == overrides, "sanitizer flags/environment")
    out, _ = raw_command(directory / "commands/version", result["compiler"]["command"],
                         [compiler, "--version"], directory, overrides)
    require(out.decode(errors="replace").splitlines()[0] == result["compiler"]["version"], "GCC version")
    for name in ("libasan.so", "libubsan.so", "libc.so.6", "libgcc_s.so.1"):
        row = result["libraries"][name]
        place = directory / "commands" / ("locate-" + name)
        raw = json.loads((place / "command.json").read_bytes())
        out, _ = raw_command(place, raw, [compiler, "-print-file-name=" + name], directory, overrides)
        path = Path(out.decode(errors="replace").strip())
        if path.is_file():
            artifact(row, path.resolve(), bound)
        else:
            require(row == {"status": "not_resolved", "command": raw}, name + " library lookup")
    source, control = directory / "control.c", directory / "control"
    artifact(result["control_source"], source, bound)
    require(source.read_text(encoding="utf-8") == gate.csv_sanitize.CONTROL, "sanitizer control source")
    artifact(result["control_binary"], control, bound)
    raw_command(directory / "commands/control-build", result["control_build"],
                [compiler, *flags, source, "-o", control], directory, overrides)
    require([r["id"] for r in result["controls"]] == ["clean", "address", "undefined"], "sanitizer control inventory")
    for row, (name, args, marker) in zip(result["controls"], [
            ("clean", [], None), ("address", ["a"], b"AddressSanitizer: heap-use-after-free"),
            ("undefined", ["u"], b"runtime error: signed integer overflow")]):
        out, err = raw_command(directory / "commands" / ("control-" + name), row["command"],
                               [control, *args], directory, overrides, 0 if marker is None else None)
        require(row["passed"] is True and (out == b"9\n" and not err if marker is None else marker in err),
                name + " sanitizer control")
    require([r["producer"] for r in result["builds"]] == list(ROLES), "sanitized build inventory")
    binaries = {}
    for row in result["builds"]:
        role = row["producer"]
        binary = directory / ("errors-" + role)
        artifact(row["binary"], binary, bound)
        require(row["source"] == emissions[role] and row["passed"] is True, role + " sanitizer source")
        raw_command(directory / "commands" / (role + "-build"), row["command"],
                    [compiler, *flags, "-I", ROOT / "compiler/runtime", "-include", gate.CONTROLS / "exit_check.h",
                     Path(emissions[role]["path"]), "-lm", "-o", binary], directory, overrides)
        binaries[role] = binary
    expected = [(role, "asan-ubsan", case["id"]) for role in ROLES for case in cases]
    require([(r["producer"], r["mode"], r["id"]) for r in result["runs"]] == expected, "sanitized scenario inventory")
    by_id = {c["id"]: c for c in cases}
    for row in result["runs"]:
        role, name = row["producer"], row["id"]
        replay_case(row, by_id[name], directory / role / name, binaries[role], oracle, overrides)
    require(result["executions"] == result["passed"] == len(expected) == 96 and result["failed"] == 0,
            "sanitizer execution totals")
    return len(expected)


def verify_products(report, output, compilers, zig, bound, *, require_sanitizers):
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-"),
            "current attempt location")
    require(report["host"]["platform"] == sys.platform and tuple(compilers) == ROLES
            and report["compilers"] == [{"role": role, **gate.bind(bound, path)} for role, path in compilers.items()],
            "producer identity")
    require(report["isolated_zig_caches_removed"] is True and not report["cache_cleanup_errors"]
            and all(not (work / name).exists() for name in ("zig-local", "zig-global")), "private cache cleanup")
    cases, oracle, frozen = gate.load_frozen(bound)
    require(report["frozen"] == frozen and report["oracle_controls"] == gate.oracle_controls(oracle, cases),
            "frozen oracle and controls")
    require(report["cases"] == 48 and report["applicable_cases"] == len(cases), "original scenario inventory")
    require([r["producer"] for r in report["original_literal_checks"]] == list(ROLES), "hex literal checks")
    source = gate.FIXTURES / "programs/utf8_consumed_failure.yv"
    for row in report["original_literal_checks"]:
        role = row["producer"]
        out, err = raw_command(work / "commands" / (role + "-original-hex-supported"), row["command"],
                               [compilers[role], "check", source], ROOT, {"PATH": ""})
        require(row["passed"] is True and row["source"] == identity(source)
                and gate.original_literal_accepted(role, source, row["command"], out, err), role + " original literal")
    row = report["zig"]
    artifact({k: row[k] for k in ("path", "bytes", "sha256")}, zig, bound)
    out, _ = raw_command(work / "commands/zig-version", row["command"], [zig, "version"], ROOT, {})
    require(out.decode().strip() == row["version"] == gate.producers.lock_version(), "locked Zig version")
    replay_cleanup(report, work, zig, bound)
    emissions = replay_matrix(report, work, compilers, zig, gate.FIXTURES / "driver.yv", cases, oracle, bound)
    windows, win_source, win_inputs = gate.load_windows_counterparts(bound)
    result = report["windows_counterparts"]
    require(result["inputs"] == win_inputs and result["case_count"] == 4, "Windows fixture identities")
    if sys.platform == "win32":
        require(result["status"] == "passed" and result["applicable_cases"] == 4, "Windows counterpart completion")
        replay_windows_controls(result["native_controls"], windows, work, bound)
        replay_matrix(result, work, compilers, zig, win_source, windows, oracle, bound, windows=True)
        win_count = 16
    else:
        require(result["status"] == "not_applicable" and result["applicable_cases"] == result["executions"] == 0
                and not any(result[k] for k in ("runs", "emissions", "builds")), "POSIX counterpart boundary")
        win_count = 0
    native = len(cases) * 4 + win_count
    require(report["total_native_executions"] == native and report["native_applicable_cases"] == len(cases) + win_count // 4,
            "native platform totals")
    sanitized = replay_sanitizers(report["sanitizers"], work, emissions, cases, oracle, bound, require_sanitizers)
    wanted_checks = ["frozen_contracts_and_independent_expectations", "oracle_positive_and_negative_controls",
                     "producer_identity", "original_hexadecimal_source_supported", "allocation_exit_controls",
                     "native_products_and_frozen_scenarios", "windows_native_counterparts", "independent_sanitizers",
                     "isolated_build_cache_cleanup", "inputs_unchanged_during_run"]
    require([row["id"] for row in report["checks"]] == wanted_checks
            and all(row["passed"] is True for row in report["checks"]) and not report["changed_inputs"],
            "complete gate checks")
    # Some identities (e.g. the native control receipt) are independently read
    # during replay rather than originally bound by the producer.
    require(all(gate.producers.digest(p) == h for p, h in report["bound_inputs"].items())
            and all(gate.producers.digest(p) == h for p, h in bound.items()), "bound inputs")
    return {"native_executions": native, "windows_counterpart_executions": win_count,
            "sanitizer_executions": sanitized, "cleanup_controls": 4, "oracle_controls": 6}


def verify(output, bootstrap_output, archive):
    bound = {}
    compilers, zig, upstream = gate.selfhost_digest.complete_producer(bootstrap_output, bound, frozen=True)
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    environment = core_environment.inspect(ROOT, os.environ, require_source_free=True)
    require(report["schema"] == "yavo-selfhost-errors/1" and report["status"] == "passed"
            and report["formal"] is True and report["reference_mode"] == "frozen-fixtures"
            and report["bootstrap"]["receipt_sha256"] == upstream["receipt_sha256"]
            and report["source_free_before"] == report["source_free_after"] == environment, "formal source-free producer")
    counts = verify_products(report, output, dict(compilers), zig, bound, require_sanitizers=sys.platform == "linux")
    package = verify_package(output, archive, prefix="selfhost-errors")
    return {**counts, "bootstrap_receipt_sha256": upstream["receipt_sha256"],
            "application_receipt_sha256": gate.execution.sha(raw),
            "reference_mode": "frozen-fixtures", "package": package}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--errors-output", type=Path, default=ROOT / "compiler/target/ci/selfhost-errors")
    parser.add_argument("--archive", type=Path, default=ROOT / "compiler/target/ci/selfhost-errors.tar.gz")
    args = parser.parse_args()
    output, archive = args.errors_output.resolve(), args.archive.resolve()
    report = {"schema": "yavo-selfhost-errors-verification/1", "status": "failed"}
    try:
        report.update(verify(output, args.bootstrap_output.resolve(), archive), status="passed")
    except Exception as error:
        report["error"] = str(error)
    gate.execution.save(archive.with_suffix(archive.suffix + ".verification.json"), report)
    print(json.dumps(report))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())

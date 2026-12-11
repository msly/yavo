#!/usr/bin/env python3
"""Frozen runtime I/O, fatal-write and Arena contracts without the Rust harness.

Formal acceptance requires the complete source-free Full bootstrap. The explicit
preflight option is useful during development but never qualifies retirement.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
import core_environment
import csv_sanitize
import csv_support as support
import selfhost_driver as driver

ROOT = support.ROOT
FIXTURES = ROOT / "selfhost/tests/runtime104"
REVISION = "82ed3252026e240abb584697727308b5bb95c954"
FREEZE_SHA256 = "023d7001d5d63c37a5877eaa0f62bcffa08cac0ee029a5a2ad2a6248a1fda2d2"
SCHEMA = "yavo-runtime-retirement/1"
NATIVE_MODES = ("debug", "release")
STAGES = ("stage1", "stage2")
NATIVE_FLAGS = ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK"]
BASE_ENV = {"LC_ALL": "C", "YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"}
SAN_ENV = {**BASE_ENV, "ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:abort_on_error=0",
           "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1"}
REMOVED_ENV = ("LD_PRELOAD", "LD_LIBRARY_PATH", "CFLAGS", "CPPFLAGS", "LDFLAGS",
               "GCC_EXEC_PREFIX", "COMPILER_PATH", "LIBRARY_PATH", "CPATH",
               "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "YAVO_CC", "ASAN_OPTIONS", "UBSAN_OPTIONS")
LIBRARIES = ("libasan.so", "libubsan.so", "libc.so.6", "libgcc_s.so.1")
BOUNDARIES = {
    "native": "locked Zig Debug and Release, both qualified Yavo frontends",
    "sanitizers": "Linux external GCC ASan/UBSan; all applicable runtime scenarios and three capability controls",
    "excluded": ["ThreadSanitizer", "LeakSanitizer", "sanitizers outside Linux",
                 "retired YAVO_CC override diagnostics (covered by the ordinary-driver contract)"],
}


def require(condition, detail):
    if not condition:
        raise ValueError("runtime retirement: " + detail)


def bind(bound, path):
    return csv_sanitize.bind(bound, path)


def contract():
    path = FIXTURES / "freeze.json"
    require(support.digest(path) == FREEZE_SHA256, "frozen manifest changed")
    freeze = json.loads(path.read_bytes())
    require(freeze["schema"] == "yavo-runtime104-input-freeze/1"
            and freeze["reference_revision"] == REVISION
            and freeze["candidate_output_used"] is False, "frozen provenance")
    for name, item in freeze["files"].items():
        source = FIXTURES / name
        require(source.is_file() and not source.is_symlink()
                and source.stat().st_size == item["bytes"]
                and support.digest(source) == item["sha256"], "frozen source " + name)
    cases = json.loads((FIXTURES / "cases.json").read_bytes())
    require(cases["schema"] == "yavo-runtime104-scenarios/1"
            and cases["derived_from_revision"] == REVISION
            and cases["candidate_output_used"] is False, "scenario provenance")
    return freeze, cases["programs"]


def initial_inputs(bound):
    freeze, programs = contract()
    files = [FIXTURES / "freeze.json", *[FIXTURES / name for name in freeze["files"]],
             ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock"]
    files.extend(ROOT / "tools/ci" / name for name in (
        "runtime_retirement.py", "runtime_retirement_receipt.py", "csv_support.py", "windows_support.py",
        "csv_sanitize.py", "csv_receipt.py", "selfhost_driver.py", "full_fixture_receipt.py",
        "core_environment.py", "test_summary_receipt.py", "package_test_summary.py"))
    for path in files:
        bind(bound, path)
    return freeze, programs


def records_fixture():
    records = [f"input:{i}:中文:abcdefghijklmnopqrstuvwxyz" for i in range(2048)]
    long = "long:" + "x" * 70000 + ":終"
    input_data = "".join(line + ("\r\n" if i % 2 == 0 else "\n") for i, line in enumerate(records))
    input_data += long + "\n\n"
    expected = sorted(records + [long, ""] + [f"write:{i}:{j}" for i in range(4) for j in range(200)])
    return input_data.encode("utf-8"), expected


def rust_lines(data):
    """Rust str::lines: LF/CRLF only; a final bare CR remains data."""
    text = data.decode("utf-8", errors="strict")
    parts = text.split("\n")
    result = [line[:-1] if line.endswith("\r") else line for line in parts[:-1]]
    if parts[-1]:
        result.append(parts[-1])
    return result


def input_bytes(scenario):
    return {"devnull": None, "input-line": b"input\n", "records": records_fixture()[0]}[scenario["stdin"]]


def expected_redirections(scenario):
    return {name: scenario[name + "_error"] for name in ("stdout", "stderr") if scenario[name + "_error"]}


def source_argument(source):
    """Pass the original Rust oracle's forward-slash source spelling to emit-c.

    The compiler preserves this argument in a single-file panic location. A
    string replacement also handles saved Windows paths in a Linux reader.
    """
    return str(source).replace("\\", "/")


def emission_arguments(compiler, source, generated):
    return [compiler, "emit-c", source_argument(source), "-o", generated]


def output_matches(scenario, source, record, stdout, stderr):
    wanted = scenario["oracle"]
    require(type(record.get("exit_code")) is int and record["exit_code"] == wanted["exit"]
            and record.get("timed_out") is False and record.get("launch_error") is None,
            scenario["id"] + " completion")
    require(b"AddressSanitizer" not in stderr and b"runtime error:" not in stderr,
            scenario["id"] + " sanitizer diagnostic")
    if wanted["kind"] == "records":
        require(stderr == b"" and sorted(rust_lines(stdout)) == records_fixture()[1],
                "concurrent record multiset (2048 UTF-8 inputs, long/empty records, 800 writes)")
    else:
        require(stdout == wanted["stdout"].encode("utf-8"), scenario["id"] + " stdout")
        if wanted["kind"] == "exact":
            expected = wanted["stderr"].replace("{source}", source_argument(source)).encode("utf-8")
            require(stderr == expected, scenario["id"] + " stderr")
        else:
            require(wanted["kind"] == "contains" and
                    all(part.encode("utf-8") in stderr for part in wanted["stderr_contains"]),
                    scenario["id"] + " original stderr predicates")
    return True


def matrix(programs, platform, sanitizers):
    require(platform in ("linux", "darwin", "win32"), "unsupported native platform")
    require(sanitizers in ("required", "off"), "unknown sanitizer mode")
    require(sanitizers != "required" or platform == "linux", "external sanitizers require Linux")
    rows = []
    for program in programs:
        if platform not in program["platforms"]:
            continue
        roles = STAGES if program["language"] == "yavo" else ("runtime",)
        for frontend in roles:
            for mode in (*NATIVE_MODES, *(("asan-ubsan",) if sanitizers == "required" else ())):
                rows.append((program, frontend, mode))
    return rows


def run_key(program, frontend, mode):
    return program["id"] + "/" + frontend + "/" + mode


def compile_arguments(compiler, source, binary, includes, mode):
    if mode == "asan-ubsan":
        return [compiler, *csv_sanitize.FLAGS, "-I", includes, source, "-lm", "-o", binary]
    flags = [*NATIVE_FLAGS, *( ["-O0", "-g"] if mode == "debug" else ["-O2", "-s"] )]
    return [compiler, "cc", *flags, "-I", includes, source, "-lm", "-o", binary]


def qualified_producers(bootstrap_output, bound, preflight=None):
    if preflight is not None:
        require(len(preflight) == 2, "preflight needs stage1 and stage2")
        producers = [(role, Path(path).resolve()) for role, path in zip(STAGES, preflight)]
        for _, path in producers:
            bind(bound, path)
        require(producers[0][1] != producers[1][1], "preflight frontends must be distinct files")
        return producers, None, None
    require(bootstrap_output is not None, "--bootstrap-output must qualify a complete Full bootstrap")
    path = Path(bootstrap_output).resolve()
    if path.is_dir():
        path /= "receipt.json"
    receipt = json.loads(path.read_bytes())
    require(receipt.get("validation_tier") == "full-fixtures"
            and driver.reference_mode(receipt) == "frozen-fixtures", "complete source-free Full bootstrap required")
    environment = core_environment.inspect(ROOT, os.environ, require_source_free=True)
    producers, upstream = driver.bootstrap_drivers(path, bound)
    require([role for role, _ in producers] == list(STAGES) and "full_fixtures" in upstream,
            "both fully qualified producers required")
    return producers, upstream, environment


def execute(argv, logs, cwd, environment, overrides, timeout, scenario=None):
    options = {} if scenario is None else {
        "stdin": input_bytes(scenario), "stdout_error": scenario["stdout_error"],
        "stderr_error": scenario["stderr_error"]}
    return support.execute(argv, logs, cwd, environment, overrides, timeout, **options)


def control_matches(name, record, out, err):
    require(not record["timed_out"] and record["launch_error"] is None
            and type(record["exit_code"]) is int, "sanitizer control completion")
    if name == "clean":
        require(record["exit_code"] == 0 and out == b"9\n" and err == b"", "clean sanitizer control")
    else:
        marker = {"address": b"AddressSanitizer: heap-use-after-free",
                  "undefined": b"runtime error: signed integer overflow"}[name]
        require(record["exit_code"] > 0 and marker in err, "sanitizer capability " + name)


def produce(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output)).resolve()
    bound = {}
    report = {"schema": SCHEMA, "status": "failed", "formal": args.selfhost_preflight is None,
              "reference_mode": "frozen-fixtures" if args.selfhost_preflight is None else "development-preflight",
              "work": str(work), "platform": sys.platform, "sanitizers": args.sanitizers,
              "boundaries": BOUNDARIES, "emissions": [], "builds": [], "runs": [], "controls": [],
              "changed_inputs": []}
    def persist():
        report["inputs"] = dict(sorted(bound.items()))
        support.save(work / "receipt.json", report)
        support.save(output / "receipt.json", report)
    try:
        freeze, programs = initial_inputs(bound)
        report["freeze_sha256"] = FREEZE_SHA256
        producers, upstream, environment_before = qualified_producers(args.bootstrap_output, bound, args.selfhost_preflight)
        report.update(bootstrap=upstream, source_free_before=environment_before,
                      compilers=[{"role": name, "artifact": support.identity(path)} for name, path in producers])
        zig, version, archive_sha = support.locked_zig()
        report["zig"] = {"artifact": bind(bound, zig), "version": version, "locked_archive_sha256": archive_sha}
        if upstream is not None:
            require(str(zig) == upstream["zig"]["path"] and support.digest(zig) == upstream["zig"]["sha256"],
                    "current Zig differs from qualified bootstrap")
        plan = matrix(programs, sys.platform, args.sanitizers)
        report["not_applicable"] = [{"id": p["id"], "platforms": p["platforms"]}
                                    for p in programs if sys.platform not in p["platforms"]]
        inputs = work / "inputs"
        inputs.mkdir()
        for name in ("freeze.json", *freeze["files"]):
            shutil.copyfile(FIXTURES / name, inputs / name)
        shutil.copyfile(ROOT / "compiler/runtime/yavo_rt.h", inputs / "yavo_rt.h")
        (inputs / "records.bin").write_bytes(records_fixture()[0])
        (inputs / "records-expected.json").write_bytes((json.dumps(records_fixture()[1], ensure_ascii=False) + "\n").encode("utf-8"))
        report["copied_inputs"] = [support.identity(path) for path in sorted(inputs.iterdir())]
        environment = {key: value for key, value in os.environ.items() if key not in REMOVED_ENV}
        version_run, out, err = execute([zig, "version"], work / "tools/zig-version", work, environment, BASE_ENV, 30)
        report["zig"]["version_command"] = version_run
        require(csv_sanitize.completed(version_run) and out.strip().decode("utf-8") == version and not err,
                "locked Zig version")
        gcc = None
        if args.sanitizers == "required":
            location = shutil.which("gcc", path=environment.get("PATH"))
            require(location is not None, "external GCC required")
            gcc = Path(location).resolve()
            report["gcc"] = {"artifact": bind(bound, gcc), "flags": csv_sanitize.FLAGS, "libraries": []}
            command, out, err = execute([gcc, "--version"], work / "tools/gcc-version", work, environment, BASE_ENV, 30)
            report["gcc"]["version_command"] = command
            require(csv_sanitize.completed(command) and out and not err and b"gcc" in out.lower(), "GCC version")
            for name in LIBRARIES:
                command, out, err = execute([gcc, "-print-file-name=" + name], work / "tools" / name, work, environment, BASE_ENV, 30)
                library = Path(out.decode("utf-8").strip()).resolve()
                require(csv_sanitize.completed(command) and not err and library.is_file(), "GCC library " + name)
                report["gcc"]["libraries"].append({"name": name, "artifact": bind(bound, library), "command": command})
            control = inputs / "sanitizer-control.c"
            control.write_text(csv_sanitize.CONTROL, encoding="utf-8")
            binary = work / "sanitizer-control"
            command, _, _ = execute([gcc, *csv_sanitize.FLAGS, control, "-o", binary], work / "controls/build",
                                     work, environment, SAN_ENV, 120)
            report["control_build"] = {"source": support.identity(control), "command": command}
            require(csv_sanitize.completed(command), "sanitizer control build")
            report["control_build"]["binary"] = support.identity(binary)
            for name, arg in (("clean", []), ("address", ["a"]), ("undefined", ["u"])):
                command, out, err = execute([binary, *arg], work / "controls" / name, work, environment, SAN_ENV, 30)
                row = {"id": name, "command": command, "passed": False}
                report["controls"].append(row)
                control_matches(name, command, out, err)
                row["passed"] = True
        emitted = {}
        for program in programs:
            if program["language"] != "yavo" or sys.platform not in program["platforms"]:
                continue
            source = inputs / program["file"]
            for role, compiler in producers:
                generated = work / "emitted" / program["id"] / (role + ".c")
                generated.parent.mkdir(parents=True, exist_ok=True)
                command, out, err = execute(emission_arguments(compiler, source, generated),
                    work / "emissions" / program["id"] / role, work, environment, {**BASE_ENV, "PATH": ""}, 120)
                row = {"program": program["id"], "frontend": role, "source_argument": source_argument(source), "command": command}
                report["emissions"].append(row)
                require(csv_sanitize.completed(command) and not out and not err and generated.is_file(),
                        "Yavo C emission " + program["id"] + "/" + role)
                row["c"] = support.identity(generated)
                emitted[(program["id"], role)] = generated
            require(emitted[(program["id"], "stage1")].read_bytes() == emitted[(program["id"], "stage2")].read_bytes(),
                    "stage1/stage2 C equality " + program["id"])
        for program, frontend, mode in plan:
            key = run_key(program, frontend, mode)
            source = inputs / program["file"]
            c_file = emitted[(program["id"], frontend)] if program["language"] == "yavo" else source
            directory = work / "products" / key
            directory.mkdir(parents=True)
            binary = directory / ("probe" + (".exe" if sys.platform == "win32" else ""))
            env = SAN_ENV if mode == "asan-ubsan" else BASE_ENV
            compiler = gcc if mode == "asan-ubsan" else zig
            command, _, _ = execute(compile_arguments(compiler, c_file, binary, inputs, mode),
                                    work / "builds" / key, work, environment, env, support.backend_build_timeout(sys.platform, 180))
            build = {"id": key, "program": program["id"], "frontend": frontend, "mode": mode, "command": command}
            report["builds"].append(build)
            require(csv_sanitize.completed(command) and binary.is_file(), "build " + key)
            build["binary"] = support.identity(binary)
            for scenario in program["scenarios"]:
                command, out, err = execute([binary, *scenario["args"]], work / "runs" / key / scenario["id"],
                                            work, environment, env, 30, scenario)
                row = {"id": key + "/" + scenario["id"], "command": command, "passed": False}
                report["runs"].append(row)
                output_matches(scenario, source, command, out, err)
                support.validate_output_redirections(command, expected_redirections(scenario))
                row["passed"] = True
            persist()
        report["source_free_after"] = (core_environment.inspect(ROOT, os.environ, require_source_free=True)
                                        if report["formal"] else None)
        require(report["source_free_after"] == report["source_free_before"], "source-free environment changed")
        report["changed_inputs"] = [name for name, value in bound.items() if support.digest(Path(name)) != value]
        require(not report["changed_inputs"], "bound input changed during execution")
        report["counts"] = {"native": sum(1 for row in report["runs"] if "/asan-ubsan/" not in row["id"]),
                            "sanitizer": sum(1 for row in report["runs"] if "/asan-ubsan/" in row["id"]),
                            "controls": len(report["controls"]), "emissions": len(report["emissions"]),
                            "builds": len(report["builds"])}
        report["status"] = "passed"
    except Exception as error:
        report["error"] = str(error)
    finally:
        persist()
    print(json.dumps({"status": report["status"], "formal": report["formal"], "work": str(work),
                      "counts": report.get("counts"), "error": report.get("error")}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bootstrap-output", type=Path)
    source.add_argument("--selfhost-preflight", nargs=2, metavar=("STAGE1", "STAGE2"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sanitizers", choices=("required", "off"), default="required" if sys.platform == "linux" else "off")
    return produce(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())

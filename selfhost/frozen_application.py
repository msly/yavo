"""Build an application with the selected selfhost compiler and run its frozen scenarios."""
from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
SUPPORT = ROOT / "tools/ci/csv_support.py"


def command_support():
    spec = importlib.util.spec_from_file_location("frozen_application_commands", SUPPORT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _snapshot(directory, blobs):
    """Keep portable copies of fixture bytes, including filenames unsupported by ZIP uploads."""
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("application removed or replaced its scenario directory")
    files = {}
    for path in sorted(directory.rglob("*")):
        key = path.relative_to(directory).as_posix()
        if path.is_symlink():
            files[key] = {"kind": "symlink", "target": os.readlink(path)}
        elif path.is_dir():
            files[key] = {"kind": "directory"}
        elif path.is_file():
            data = path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            blob = blobs / sha
            if not blob.exists():
                blob.write_bytes(data)
            files[key] = {"kind": "file", "bytes": len(data), "sha256": sha}
        else:
            files[key] = {"kind": "special"}
    return files


def _materialize(place, files):
    place.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        path = (place / name).resolve()
        if not path.is_relative_to(place) or path == place:
            raise ValueError("fixture path escapes its scenario: " + str(name))
        path.parent.mkdir(parents=True, exist_ok=True)
        if data is None:
            path.mkdir()
        else:
            path.write_bytes(data)


def _completed(command, code=0):
    return command["exit_code"] == code and not command["timed_out"] and command["launch_error"] is None


def stdin_case(case):
    return ([], {}, case["stdin"].encode("ascii"), case["exit_code"],
            case["stdout"].encode("ascii"), case["stderr"].encode("ascii"))


def check(name, record, cases, entry, selfhost, zig, directory, environment, frontend_environment,
          cc_flags, exe, scenario=stdin_case, match_stderr=None):
    support = command_support()
    directory = directory.resolve()
    directory.mkdir(parents=True)
    commands = directory / "commands"
    blobs = directory / "blobs"
    blobs.mkdir()
    generated = directory / (name + ".c")
    overrides = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"}
    frontend_overrides = {**overrides, "PATH": ""}
    record["compiler"] = support.identity(selfhost)
    emitted, _, _ = support.execute([selfhost, "emit-c", entry, "-o", generated], commands / "emit",
                                     ROOT, frontend_environment, frontend_overrides, 60)
    record["emit"] = emitted
    if not _completed(emitted) or not generated.is_file():
        record["error"] = "selfhost could not emit the application's C"
        return record
    record["generated_c"] = support.identity(generated)
    record["binaries"] = {}
    for mode in ("debug", "release"):
        if "-DYV_ALLOC_CHECK" not in cc_flags[mode]:
            raise ValueError("application candidate must use allocation checking")
        binary = directory / mode / "selfhost" / ("yavo-" + name + exe)
        binary.parent.mkdir(parents=True)
        built, _, _ = support.execute([zig, "cc", *cc_flags[mode], "-I", ROOT / "compiler/runtime",
                                      generated, "-o", binary], commands / ("build-" + mode),
                                      ROOT, environment, overrides, 600)
        record["builds"][mode] = {"selfhost": built}
        if not _completed(built) or not binary.is_file():
            record["error"] = "application build failed in " + mode
            return record
        record["binaries"][mode] = support.identity(binary)

    passed = True
    executions = 0
    for case in cases:
        applicable = os.name in case.get("platforms", [os.name])
        row = {"id": case["id"], "applicable": applicable}
        record["scenarios"].append(row)
        if not applicable:
            continue
        args, files, stdin, code, stdout, stderr = scenario(case)
        row["modes"] = {}
        for mode, binary in record["binaries"].items():
            place = directory / "cases" / case["id"] / mode
            _materialize(place, files)
            before = _snapshot(place, blobs)
            command, out, err = support.execute(
                [binary["path"], *args], commands / ("run-" + case["id"] + "-" + mode),
                place, environment, overrides, 10, stdin=stdin)
            executions += 1
            after = _snapshot(place, blobs)
            stderr_ok = (err == stderr if match_stderr is None else match_stderr(case, err, stderr))
            expected = (_completed(command, code) and out == stdout and stderr_ok and before == after)
            row["modes"][mode] = {"selfhost": command, "matches_expectation": expected,
                                  "inputs_before": before, "inputs_after": after}
            passed = passed and expected
            shutil.rmtree(place)
    record["applicable"] = sum(r["applicable"] for r in record["scenarios"])
    record["executions"] = executions
    record["passed"] = passed and record["applicable"] > 0
    return record

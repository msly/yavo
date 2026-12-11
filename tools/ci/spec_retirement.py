#!/usr/bin/env python3
"""Replay the entire original 129-case specification with qualified frontends."""
from __future__ import annotations
import argparse
import ast
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import core_environment
import csv_support as support
import csv_sanitize
import filesystem_retirement as evidence
import selfhost_driver as driver
from spec104.lexical import signature

ROOT = support.ROOT
SUITE = ROOT / "yavo-tests"
FREEZE = ROOT / "tools/ci/spec104/freeze.json"
FREEZE_SHA256 = "4f51f853acbb17498ba920e7a38fccb7cb21e50d55782faa66f1c4156ed6ab33"
PROBES = ROOT / "tools/ci/spec104/probes.json"
PROBES_SHA256 = "17b45feb27ef592404dd73a0c05e1a0174f84914c8f255e348f7a630721b55cb"
SCHEMA = "yavo-spec-retirement/1"
PLATFORMS = {"linux": "linux", "darwin": "macos", "win32": "windows"}
STAGES = ("stage1", "stage2")
MODES = ("debug", "release")
EXE = ".exe" if os.name == "nt" else ""
MARKERS = ("AddressSanitizer", "ThreadSanitizer", "UndefinedBehaviorSanitizer", "runtime error:", "ubsan_rt", "LeakSanitizer")
REMOVE_ENV = ("YAVO_CC", "YAVO_CACHE_DIR", "YAVO_CACHE_TRACE", "YAVO_ALLOC_CHECK", "YAVO_NO_CACHE",
              "LD_PRELOAD", "LD_LIBRARY_PATH", "CFLAGS", "CPPFLAGS", "LDFLAGS", "CPATH",
              "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "ASAN_OPTIONS", "UBSAN_OPTIONS", "TSAN_OPTIONS")


def require(value, detail):
    if not value:
        raise ValueError("spec retirement: " + detail)


def same_json(a, b):
    return json.dumps(a, sort_keys=True, ensure_ascii=False, allow_nan=False) == json.dumps(b, sort_keys=True, ensure_ascii=False, allow_nan=False)


def read_json(data):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate JSON key")
        return result
    return json.loads(data, object_pairs_hook=unique, parse_constant=lambda value: (_ for _ in ()).throw(ValueError("invalid JSON number " + value)))


class Outcome(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason
        super().__init__(reason)


def insist(value, reason):
    if not value:
        raise Outcome("wrong", reason)


def dependency_paths():
    pending = [Path(__file__), ROOT / "tools/ci/spec_retirement_receipt.py",
               ROOT / "tools/ci/windows_support.py", ROOT / "selfhost/bootstrap.py"]
    found = set()
    while pending:
        path = pending.pop().resolve()
        if path in found:
            continue
        found.add(path)
        for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
            names = [n.name for n in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            for name in names:
                relative = Path(*name.split(".")).with_suffix(".py")
                for folder in (ROOT / "tools/ci", ROOT / "tools/seed", ROOT / "selfhost"):
                    child = folder / relative
                    if child.is_file() and child.resolve() not in found:
                        pending.append(child)
    return sorted(found)


def frozen_inputs():
    require(support.digest(FREEZE) == FREEZE_SHA256, "original inventory changed")
    require(support.digest(PROBES) == PROBES_SHA256, "original sanitizer probes changed")
    freeze = read_json(FREEZE.read_bytes())
    require(freeze["original_commit"] == "82ed3252026e240abb584697727308b5bb95c954", "original provenance")
    bound = {str(FREEZE): FREEZE_SHA256, str(PROBES): PROBES_SHA256}
    for row in freeze["inputs"]:
        path = ROOT / row["path"]
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ROOT)
                and type(row["bytes"]) is int and path.stat().st_size == row["bytes"]
                and support.digest(path) == row["sha256"], "original input changed: " + row["path"])
        bound[str(path)] = row["sha256"]
    for path in [*dependency_paths(), ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock"]:
        driver.bind(bound, path)
    manifest = read_json((SUITE / "MANIFEST.json").read_bytes())
    require(len(manifest) == 129 and len({r["id"] for r in manifest}) == 129, "complete original manifest")
    require(Counter(r["kind"] for r in manifest) == {"check-fail": 52, "check-pass": 34, "run-pass": 20,
            "run-panic": 10, "run-allowed": 1, "run-exit": 1, "fix-auto": 4, "fix-candidate": 3, "report": 4}, "original kind inventory")
    for row in manifest:
        require(support.digest(SUITE / row["file"]) == row["source_sha256"], "manifest source identity " + row["id"])
    baseline = {s.strip() for s in (ROOT / "compiler/tests/conformance_baseline.txt").read_text().splitlines()
                if s.strip() and not s.startswith("#")}
    superseded = dict(s.split(" ", 1) for s in (ROOT / "compiler/tests/conformance_superseded.txt").read_text().splitlines()
                      if s.strip() and not s.startswith("#"))
    require(len(baseline) == 124 and set(superseded) == {"T-V1", "T-GF2"}
            and {r["id"] for r in manifest} - baseline - set(superseded) == {"T-GR9", "T-P3", "T-R2"}, "frozen baseline partition")
    return manifest, baseline, superseded, bound


def qualify(bootstrap_output, bound, preflight=None):
    if preflight is not None:
        require(len(preflight) == 2, "development requires two producer files")
        stages = [(role, Path(path).resolve()) for role, path in zip(STAGES, preflight)]
        require(stages[0][1] != stages[1][1], "distinct frontend files required")
        for _, path in stages:
            driver.bind(bound, path)
        return stages, None, None
    require(bootstrap_output is not None, "complete Full bootstrap required")
    path = Path(bootstrap_output).resolve()
    if path.is_dir():
        path /= "receipt.json"
    report = read_json(path.read_bytes())
    require(report.get("validation_tier") == "full-fixtures" and driver.reference_mode(report) == "frozen-fixtures",
            "complete frozen Full bootstrap required")
    before = core_environment.inspect(ROOT, os.environ, require_source_free=True)
    stages, upstream = driver.bootstrap_drivers(path, bound)
    require([r for r, _ in stages] == list(STAGES) and "full_fixtures" in upstream, "qualified two-frontend inventory")
    return stages, upstream, before


def clean_environment():
    return {k: v for k, v in os.environ.items() if k not in REMOVE_ENV}


def overrides(work, zig):
    return {"LC_ALL": "C", "YAVO_HOME": str(zig.parents[2]), "YAVO_NO_CACHE": "1", "YAVO_ALLOC_CHECK": "1",
            "ZIG_GLOBAL_CACHE_DIR": str(work / "empty-caches/global"),
            "ZIG_LOCAL_CACHE_DIR": str(work / "empty-caches/local")}


class Session:
    """One deterministic protocol for production and read-only archive replay."""
    def __init__(self, work, common, *, replay=None, platform=None):
        self.work, self.common = Path(work), common
        self.replay, self.platform = replay is not None, platform or sys.platform
        self.expected = replay or {}
        self.commands, self.artifacts, self.index = [], {}, 0
        self.environment = clean_environment()

    def directory(self, path):
        if not self.replay:
            path.mkdir(parents=True, exist_ok=True)
        require(path.is_dir() and not path.is_symlink() and path.resolve().is_relative_to(self.work), "owned evidence directory")
        return path

    def read(self, path):
        path = Path(path)
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(self.work), "owned raw artifact " + str(path))
        data = path.read_bytes()
        self.artifacts[str(path)] = {"path": str(path), "bytes": len(data), "sha256": support.sha(data)}
        return data

    def file(self, path, data):
        if not self.replay:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        require(self.read(path) == data, "exact protocol file " + str(path))
        return path

    def command(self, label, argv, *, cwd=ROOT, timeout=10, extra=None):
        directory = self.work / "commands" / label
        env = {**self.common, **(extra or {})}
        if self.replay:
            rows = self.expected["commands"]
            require(self.index < len(rows) and rows[self.index]["id"] == label, "ordered command inventory " + label)
            row = rows[self.index]["record"]
        else:
            row, _, _ = support.execute(argv, directory, cwd, self.environment, env, timeout)
        self.commands.append({"id": label, "record": row})
        self.index += 1
        require(type(row.get("exit_code")) is int, "integer exit code " + label)
        display = [v.decode("utf-8", "backslashreplace") if isinstance(v, bytes) else str(v) for v in argv]
        if any(isinstance(v, bytes) for v in argv):
            require(row.get("argv_bytes") == [os.fsencode(v).hex() for v in argv], "exact raw native argument bytes")
        else:
            require("argv_bytes" not in row, "unexpected raw argument encoding")
        require(same_json(row, read_json((directory / "command.json").read_bytes())), "raw command mirror")
        stdout, stderr = evidence.command_evidence(row, directory, directory, display, Path(cwd).resolve(), env,
                                                   row["exit_code"], self.platform, timeout=timeout, root=self.work)
        return row, stdout, stderr

    def finish(self):
        seen = [r["id"] for r in self.commands]
        require(len(seen) == len(set(seen)) and {p.name for p in (self.work / "commands").iterdir()} == set(seen), "complete command directory inventory")
        for path, expected in self.artifacts.items():
            file = Path(path)
            require(file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(self.work)
                    and same_json(support.identity(file), expected), "artifact changed after observation")
        if self.replay:
            require(len(self.commands) == len(self.expected["commands"]) and same_json(self.artifacts, self.expected["artifacts"]),
                    "complete raw command and artifact inventory")


def archive_inputs(session):
    """Carry every original input and the independent comparison oracles."""
    freeze = read_json(FREEZE.read_bytes())
    names = [row["path"] for row in freeze["inputs"]]
    names += [FREEZE.relative_to(ROOT).as_posix(), PROBES.relative_to(ROOT).as_posix(), "tools/ci/spec104/lexical.py"]
    require(len(names) == len(set(names)) == 143, "complete original-input mirror inventory")
    directory = session.directory(session.work / "inputs")
    expected_dirs = set()
    for name in names:
        path = Path(name)
        require(not path.is_absolute() and ".." not in path.parts, "safe original-input mirror path")
        session.file(directory / path, (ROOT / path).read_bytes())
        expected_dirs.update(p.as_posix() for p in path.parents if p != Path("."))
    files, dirs = set(), set()
    for path in directory.rglob("*"):
        require(not path.is_symlink(), "original-input mirror cannot contain symlinks")
        name = path.relative_to(directory).as_posix()
        if path.is_file():
            files.add(name)
        else:
            require(path.is_dir(), "regular original-input mirror entries")
            dirs.add(name)
    require(files == set(names) and dirs == expected_dirs, "exact original-input mirror file/directory inventory")


def positive_integer(value, label, maximum=(1 << 64) - 1):
    if type(value) is str and re.fullmatch(r"\+?[0-9]+", value):
        value = int(value)
    insist(type(value) is int and 0 < value <= maximum, label + " must be a positive integer or decimal string")
    return value


def runtime_limit(entry):
    return positive_integer(entry["timeout_ms"], "timeout_ms") / 1000 if "timeout_ms" in entry else 10


def build_modes(entry):
    values = entry.get("modes", ["debug"])
    insist(isinstance(values, list) and values and all(type(v) is str and v in MODES for v in values)
           and len(set(values)) == len(values), "modes must contain distinct debug/release values")
    return values


def raw_args(entry):
    values = entry.get("args_hex", [])
    insist(isinstance(values, list), "args_hex must be an array")
    result = []
    for value in values:
        insist(type(value) is str and re.fullmatch(r"(?:[0-9a-fA-F]{2})*", value) is not None, "invalid native argument hex")
        data = bytes.fromhex(value)
        insist(b"\0" not in data, "native arguments cannot contain NUL")
        result.append(data if os.name == "posix" else data.decode("utf-8"))
    return result


def fault_allocation(entry):
    if entry.get("fault_alloc_at") is None and entry.get("fault_scope") is None:
        return None
    insist(entry.get("fault_scope") == "after-main-entry", "allocation failure must start after main entry")
    return positive_integer(entry.get("fault_alloc_at"), "fault_alloc_at", (1 << 63) - 1)


def diagnostic_keys(value, errors_only=False):
    insist(isinstance(value, list), "missing diagnostics array")
    result = set()
    for item in value:
        insist(isinstance(item, dict) and type(item.get("line")) is int and item["line"] >= 0
               and isinstance(item.get("severity"), str) and isinstance(item.get("code"), str), "invalid diagnostic identity")
        if not errors_only or item["severity"] == "ERROR":
            result.add((item["severity"], item["code"], item["line"]))
    return result


def check(session, compiler, source, label):
    command, stdout, stderr = session.command(label, [compiler, "check", source, "--json-diagnostics"])
    value = read_json(stdout)
    keys = diagnostic_keys(value.get("diagnostics"))
    errors = {k for k in keys if k[0] == "ERROR"}
    insist(command["exit_code"] == (1 if errors else 0) and stderr == b"", "check exit/output contradict diagnostics")
    return value, errors


def supported_diagnostics(errors):
    insist(not any(code == "E0020" for _, code, _ in errors), "syntax error on valid original v0.5 input")
    if any(code.startswith("U") for _, code, _ in errors):
        raise Outcome("unsupported", "original source uses unsupported diagnostics: " + repr(sorted(errors)))


def judge_runtime(entry, code, stdout, stderr):
    insist(type(code) is int or code is None, "runtime exit must be integer or absent")
    try:
        out, err = (data.decode("utf-8").replace("\r\n", "\n") for data in (stdout, stderr))
    except UnicodeDecodeError:
        raise Outcome("wrong", "program output is not valid UTF-8")
    code = code if code is not None and code >= 0 else None
    sanitizer_error = any(marker in err for marker in MARKERS)
    lines = err.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    def panic(category):
        return bool(category) and code == 101 and not sanitizer_error and any(line.startswith("yavo panic [" + category + "] at ") for line in lines)
    kind = entry["kind"]
    if kind == "run-pass":
        accepted = code == 0 and out == entry.get("expected_stdout", "") and not err
    elif kind == "run-panic":
        accepted = panic(entry.get("expect_panic", entry.get("expect", ""))) and (
            "expected_stdout" not in entry or out == entry["expected_stdout"]) and (
            "expect_stderr_contains" not in entry or entry["expect_stderr_contains"] in err)
    elif kind == "run-exit":
        expected = entry.get("expect_exit")
        if isinstance(expected, str) and re.fullmatch(r"[+-]?[0-9]+", expected):
            expected = int(expected)
        valid = code is not None and code != 0 if expected == "nonzero" else (
            code is not None and type(expected) is int and -(1 << 63) <= expected < (1 << 63) and code == expected)
        marker = entry.get("expect_stderr_code", "")
        accepted = valid and marker and err.startswith("yavo: " + marker + ": ") and len(lines) == 1 and out == entry.get("expected_stdout", "")
    elif kind == "run-allowed":
        allowed = entry.get("allowed_outcomes")
        insist(isinstance(allowed, list) and allowed, "run-allowed needs nonempty allowed_outcomes")
        accepted = False
        for choice in allowed:
            insist(isinstance(choice, str), "allowed outcomes must be strings")
            if choice.startswith("stdout:"):
                accepted |= code == 0 and out == choice[7:] + "\n" and not err
            elif choice.startswith("panic:") and choice[6:]:
                accepted |= panic(choice[6:]) and len(lines) == 1
            else:
                raise Outcome("wrong", "unknown allowed outcome: " + choice)
    else:
        raise Outcome("wrong", "unknown runtime kind " + kind)
    insist(accepted, kind + ": actual exit and complete streams do not match original manifest")


def run_native(session, compiler, zig, role, entry):
    identity = role + "-" + entry["id"]
    directory = session.directory(session.work / "cases" / identity)
    source = SUITE / entry["file"]
    declared = build_modes(entry)
    args, failure, timeout = raw_args(entry), fault_allocation(entry), runtime_limit(entry)
    products = []
    for mode in MODES:
        label = identity + "-" + mode
        native = session.directory(directory / mode)
        cfile, binary = native / "fixture.c", native / ("fixture" + EXE)
        if failure is not None:
            record, out, err = session.command(label + "-emit", [compiler, "emit-c", source, "-o", cfile], timeout=120)
            insist(record["exit_code"] == 0 and out == err == b"", "allocation fixture C export failed")
            session.read(cfile)
            wrapper = session.file(native / "fault.c", ('#define YV_TEST_FAIL_AT ' + str(failure) + 'ULL\n#include "fault_alloc.h"\n#include "fixture.c"\n').encode())
            argv = [zig, "cc", "-std=c17", "-fno-strict-aliasing", "-O2" if mode == "release" else "-O0",
                    "-DYV_ALLOC_CHECK=1", "-I", ROOT / "compiler/runtime", "-I", ROOT / "compiler/tests/common", wrapper, "-o", binary]
        else:
            argv = [compiler, "build", source, "-o", binary, "--emit-c", cfile, *(["--release"] if mode == "release" else [])]
        record, out, err = session.command(label + "-build", argv,
                                           timeout=support.backend_build_timeout(session.platform, 120))
        insist(record["exit_code"] == 0 and out == err == b"", "native build failed")
        cbytes = session.read(cfile)
        session.read(binary)
        cwd = native
        if entry.get("fixture") is not None or entry.get("cwd") is not None:
            insist(entry.get("cwd", "test-dir") == "test-dir", "unknown fixture working directory")
            cwd = session.directory(native / "test-dir")
            name = entry["fixture"]
            insist(".." not in name and not Path(name).is_absolute(), "unsafe fixture path")
            data = bytes.fromhex(entry["fixture_hex"])
            insist(support.sha(data) == entry["fixture_sha256"], "fixture manifest digest")
            session.file(cwd / name, data)
        record, out, err = session.command(label + "-run", [binary, *args], cwd=cwd, timeout=timeout)
        judge_runtime(entry, record["exit_code"], out, err)
        if role == "stage2":
            other = session.work / "cases" / ("stage1-" + entry["id"]) / mode / "fixture.c"
            require(cbytes == session.read(other), "two frontend C bytes differ: " + entry["id"] + " " + mode)
        products.append({"mode": mode, "declared_by_original": mode in declared,
                         "binary": support.identity(binary), "c": support.identity(cfile), "runtime_timeout_seconds": timeout})
    return products


def apply_fix_edits(source, proposals):
    """Original UTF-8 byte-edit oracle, including duplicate/zero-width overlap."""
    edits = []
    for proposal in proposals:
        insist(proposal.get("recheck") == "passed" and isinstance(proposal.get("edits"), list)
               and proposal["edits"], "fix has not been independently rechecked")
        for edit in proposal["edits"]:
            a, b, replacement = edit.get("start"), edit.get("end"), edit.get("replacement")
            insist(type(a) is int and type(b) is int and 0 <= a <= b <= len(source)
                   and isinstance(replacement, str), "invalid fix byte range")
            try:
                source[:a].decode("utf-8"); source[:b].decode("utf-8")
            except UnicodeDecodeError:
                raise Outcome("wrong", "fix byte range splits UTF-8")
            edits.append((a, b, replacement.encode()))
    edits.sort()
    for left, right in zip(edits, edits[1:]):
        insist(right[0] >= left[1] and not (left[0] == left[1] == right[0]), "overlapping fix edits")
    result = source
    for a, b, replacement in reversed(edits):
        result = result[:a] + replacement + result[b:]
    return result


def fix_command(session, compiler, path, label):
    record, out, err = session.command(label, [compiler, "fix", path, "--json-diagnostics"])
    report = read_json(out)
    diagnostics = report.get("diagnostics")
    diagnostic_keys(diagnostics)
    count = sum(d["severity"] == "ERROR" for d in diagnostics)
    insist(report.get("schema") == "yavo-fix/1" and type(report.get("error_count")) is int
           and report["error_count"] == count and record["exit_code"] == (1 if count else 0)
           and err == b"", "fix report exit/error count/schema")
    return report


def fix_case(session, compiler, role, entry, details):
    label = role + "-" + entry["id"]
    path, source = SUITE / entry["file"], (SUITE / entry["file"]).read_bytes()
    original, errors = check(session, compiler, path, label + "-check")
    supported_diagnostics(errors)
    insist(diagnostic_keys(original["diagnostics"]) == diagnostic_keys(entry["diagnostics"]), "initial fix diagnostics differ from original code/severity/line set")
    directory = session.directory(session.work / "cases" / label)
    session.file(directory / "source-before.yv", source)
    target = directory / path.name
    if not session.replay:
        target.write_bytes(source)
    report = fix_command(session, compiler, target, label + "-fix")
    first = directory / "after-first.yv"
    if not session.replay:
        first.write_bytes(target.read_bytes())
    fixed = session.read(first)
    insist(report.get("source_sha256") == support.sha(source) and report.get("result_sha256") == support.sha(fixed)
           and report.get("dry_run") is False and type(report.get("changed")) is bool
           and report["changed"] == (source != fixed)
           and diagnostic_keys(report.get("original_diagnostics")) == diagnostic_keys(original["diagnostics"]), "fix receipt differs from actual source/result")
    applied, candidates = report.get("applied"), report.get("candidates")
    insist(isinstance(applied, list) and isinstance(candidates, list), "missing applied/candidate arrays")
    if entry["kind"] == "fix-auto":
        insist(applied and same_json(report.get("automatic"), applied)
               and all(p.get("applicability") == "automatic" for p in applied), "automatic fixture was not automatically fixed")
        insist(apply_fix_edits(source, applied) == fixed, "reported applied edits do not reproduce actual file")
        expected = (path.parent / entry["expect_fixed"]).read_bytes()
        insist(signature(fixed) == signature(expected), "fixed lexical tokens differ from original expect_fixed")
        _, errors = check(session, compiler, target, label + "-recheck")
        insist(not errors, "fixed source does not independently check")
        second = fix_command(session, compiler, target, label + "-idempotent")
        after = directory / "after-second.yv"
        if not session.replay:
            after.write_bytes(target.read_bytes())
        insist(second.get("changed") is False and second.get("applied") == []
               and session.read(after) == fixed, "automatic repair is not idempotent")
        details["fixed_tokens_equal"] = True
    else:
        insist(source == fixed and not applied, "candidate-only fixture was changed automatically")
        wanted = set(entry["expect_candidates"])
        insist({p.get("id") for p in candidates} == wanted and len(candidates) == len(wanted), "candidate inventory differs from original fixture")
        for index, proposal in enumerate(candidates):
            insist(proposal.get("applicability") == "candidate", "candidate applicability")
            text = apply_fix_edits(source, [proposal])
            candidate = session.file(directory / ("candidate-" + str(index) + ".yv"), text)
            _, errors = check(session, compiler, candidate, label + "-candidate-" + str(index))
            insist(not errors, "candidate does not independently check: " + proposal["id"])
        details["independently_rechecked_candidates"] = sorted(wanted)
    insist(session.read(target) == fixed, "actual repaired input differs from observed result")


def inner_streams(item):
    """Validate verify's complete UTF-8 streams, including bool/int separation."""
    result = []
    for stream in ("stdout", "stderr"):
        text = item.get(stream)
        require(isinstance(text, str) and item.get(stream + "_valid_utf8") is True
                and item.get(stream + "_truncated") is False
                and type(item.get(stream + "_bytes")) is int, "complete verify stream")
        raw = text.encode()
        require(item[stream + "_bytes"] == len(raw)
                and item.get(stream + "_sha256") == "sha256:" + support.sha(raw), "verify stream identity")
        result.append(raw)
    code, signal = item.get("exit_code"), item.get("signal")
    require((type(code) is int and signal is None or code is None and type(signal) is int and signal > 0)
            and item.get("timed_out") is False and type(item.get("success")) is bool
            and item["success"] == (code == 0 and signal is None)
            and item.get("ran_on") == "x86_64-linux-gnu", "actual completed verify process")
    return result


def artifact(session, item):
    path = Path(item["artifact_path"])
    raw = session.read(path)
    require(raw and item.get("artifact") == "sha256:" + support.sha(raw), "actual verify artifact identity")
    return raw


def profile_build(session, row, zig, directory, source_name, output_name, tools):
    source = directory / source_name
    session.read(source)
    target = directory / output_name
    argv = ["cc", "-std=c17", "-fno-strict-aliasing", "-target", "x86_64-linux-gnu", "-O1", "-g",
            "-fno-omit-frame-pointer", "-fno-sanitize-recover=all", *("-fsanitize=" + t for t in tools),
            "-I", str(directory), str(source), "-o", str(target)]
    require(row.get("command") == {"program": str(zig), "args": argv}, "actual sanitizer build command")
    inner_streams(row)
    passed = row.get("status") == "passed"
    require(passed == row["success"], "sanitizer build status")
    if passed:
        require(row.get("artifact_path") == str(target), "sanitizer build destination")
        artifact(session, row)
    else:
        require(row.get("status") == "failed" and row.get("artifact") is None and row.get("artifact_path") is None,
                "failed sanitizer build fabricated output")
    return passed


def profile(session, item, zig, parent, *, entry=None):
    tools = {"address-undefined": ["address", "undefined"], "thread": ["thread"]}.get(item.get("id"))
    require(tools is not None and item.get("name") == "sanitizers" and item.get("required") is True
            and item.get("tools") == tools and item.get("target") == "x86_64-linux-gnu", "requested sanitizer profile identity")
    frozen = read_json(PROBES.read_bytes())["probes"]
    directory = session.directory(parent / item["id"])
    require(session.read(directory / "probe.c") == frozen["clean"]["source"].encode(), "original clean sanitizer control")
    built = profile_build(session, item["probe_build"], zig, directory, "probe.c", "probe", tools)
    demonstrated, failed, clean_passed = [], not built, False
    if built:
        clean = item["probe_run"]
        out, err = inner_streams(clean)
        require(clean.get("command") == {"program": str(directory / "probe"), "args": []}
                and clean.get("artifact") == item["probe_build"]["artifact"] and clean.get("artifact_unchanged") is True,
                "actual clean sanitizer control execution")
        artifact(session, clean)
        clean_passed = clean["success"] and out == err == b""
        failed = not clean_passed
    probes = item.get("capability_probes", [])
    require(isinstance(probes, list) and len({p.get("tool") for p in probes}) == len(probes)
            and all(p.get("tool") in tools for p in probes), "negative capability probe inventory")
    if not built:
        require("probe_run" not in item and not probes, "failed clean build cannot claim subsequent executions")
    elif not clean_passed:
        require(not probes, "failed clean run cannot claim subsequent defect probes")
    else:
        require(len(probes) == len(tools), "each requested tool needs its actual negative probe")
    for probe in probes:
        tool = probe["tool"]
        source = directory / ("capability-" + tool + ".c")
        require(session.read(source) == frozen[tool]["source"].encode()
                and probe.get("source_path") == str(source)
                and probe.get("source_sha256") == "sha256:" + frozen[tool]["sha256"], "original defect-injection C source")
        built_probe = profile_build(session, probe["build"], zig, directory, source.name, "capability-" + tool, tools)
        detected = False
        if built_probe:
            run = probe["run"]
            out, err = inner_streams(run)
            require(run.get("command") == {"program": str(directory / ("capability-" + tool)), "args": []}
                    and run.get("artifact") == probe["build"]["artifact"] and run.get("artifact_unchanged") is True,
                    "actual negative control execution")
            artifact(session, run)
            text = err.decode()
            marker = (("AddressSanitizer" in text and "heap-use-after-free" in text) if tool == "address" else
                      ("signed integer overflow" in text and ("runtime error:" in text or "ubsan" in text.lower())) if tool == "undefined" else
                      ("ThreadSanitizer" in text and "data race" in text))
            detected = run["success"] is False and marker
            require(run.get("expected_defect_detected") is detected, "negative control detection truthfulness")
        require((probe.get("status") == "passed") is detected, "negative control status truthfulness")
        if detected:
            demonstrated.append(tool)
        else:
            failed = True
    require(("demonstrated_tools" not in item and not probes)
            or item.get("demonstrated_tools") == demonstrated, "demonstrated tools differ from actual defect detections")
    if item.get("status") == "unsupported":
        require(failed and item.get("artifact") is None and item.get("artifact_path") is None
                and item.get("build") is None and isinstance(item.get("reason"), str) and item["reason"],
                "unsupported requires an actual failed capability control and no application artifact")
        return {"id": item["id"], "status": "unsupported", "reason": item["reason"], "demonstrated_tools": demonstrated}
    require(not failed and set(demonstrated) == set(tools) and item.get("demonstrated_tools") == tools
            and item.get("status") in ("passed", "failed"), "sanitizer application lacks complete demonstrated capability")
    require(session.read(directory / "main.c") == session.read(parent / "main.c"), "sanitizer reuses the actual generated translation unit")
    require(session.read(directory / "yavo_rt.h") == (ROOT / "compiler/runtime/yavo_rt.h").read_bytes(), "sanitizer runtime snapshot")
    require(profile_build(session, item["build"], zig, directory, "main.c", "program", tools), "sanitizer application build")
    out, err = inner_streams(item)
    require(item.get("command") == {"program": str(directory / "program"), "args": []}
            and item.get("artifact") == item["build"]["artifact"] and item.get("artifact_unchanged") is True
            and type(item.get("tests_run")) is int and item["tests_run"] == 1, "independently executed sanitizer application")
    artifact(session, item)
    if entry is not None:
        judge_runtime(entry, item["exit_code"], out, err)
    return {"id": item["id"], "status": item["status"], "artifact": item["artifact"], "demonstrated_tools": demonstrated}


def verification(session, compiler, zig, program, label, *, sanitize=False, target=None, runtime_timeout=None, timeout=None):
    directory = session.directory(session.work / "cases" / label / "verify")
    argv = [compiler, "verify", program]
    if target is not None:
        argv += ["--target", target]
    argv += ["--json", "--output-dir", directory]
    if sanitize:
        argv += ["--sanitize"]
    if runtime_timeout is not None:
        argv += ["--timeout-ms", str(int(runtime_timeout * 1000))]
    # This outer budget covers the aggregate CLI. Its original per-build and
    # per-program deadlines remain independently checked in the report below.
    outer_timeout = support.backend_build_timeout(session.platform, 120) if timeout is None else timeout
    record, out, err = session.command(label + "-verify", argv, timeout=outer_timeout)
    insist(record["exit_code"] in (0, 1, 5) and err == b"", "verify did not produce original report evidence")
    report = read_json(out)
    source = program.read_bytes()
    require(report.get("schema") == "yavo-verify/1" and report.get("inputs", {}).get("source") == "sha256:" + support.sha(source)
            and type(report.get("exit_code")) is int and report["exit_code"] == record["exit_code"]
            and report.get("compiler", {}).get("executable_sha256") == "sha256:" + support.digest(compiler)
            and report.get("toolchain", {}).get("executable") == str(zig)
            and report["toolchain"].get("executable_sha256") == "sha256:" + support.digest(zig)
            and report["toolchain"].get("lock_sha256") == "sha256:" + support.digest(ROOT / "compiler/toolchain.lock"), "verify source/compiler/locked toolchain binding")
    parent = Path(report["artifact_dir"])
    require(parent.parent == directory and parent.name.startswith("run-") and Path(report["report_path"]) == parent / "report.json",
            "owned saved verify report")
    require(same_json(report, read_json(session.read(parent / "report.json")))
            and session.read(parent / "source.yv") == source, "saved verification/source mirror")
    require(report.get("dependencies", {}).get("generated_c_sha256") == "sha256:" + support.sha(session.read(parent / "main.c"))
            and session.read(parent / "yavo_rt.h") == (ROOT / "compiler/runtime/yavo_rt.h").read_bytes(), "verify generated C/runtime snapshot")
    # Original report fixtures leave verify's 5000 ms default untouched;
    # original run_sanitized explicitly supplies the manifest's 10000/3000 ms.
    require(type(report.get("policy", {}).get("timeout_ms")) is int
            and report["policy"]["timeout_ms"] == (5000 if runtime_timeout is None else int(runtime_timeout * 1000))
            and report["policy"].get("build_timeout_ms") == 120000, "original separate runtime/build deadlines")
    checks = report.get("checks")
    require(isinstance(checks, list) and len({c.get("id") for c in checks}) == len(checks), "complete unique verification checks")
    for name in ("front_end", "toolchain", "build"):
        selected = [c for c in checks if c.get("name") == name]
        insist(len(selected) == 1 and selected[0].get("status") == "passed", name + " did not actually pass")
        inner_streams(selected[0])
    by_id = {c["id"]: c for c in checks}
    front, toolchain, build = (by_id[name] for name in ("front_end", "toolchain", "build"))
    require(front.get("command") == {"program": str(compiler), "args": ["check", str(program), "--json", "--emit-c", str(parent / "main.c")]}
            and front.get("artifact_path") == str(parent / "source.yv")
            and artifact(session, front) == source, "actual original-source frontend command")
    require(toolchain.get("command") == {"program": str(zig), "args": ["version"]}
            and toolchain.get("artifact_path") == str(zig) and toolchain.get("artifact") == "sha256:" + support.digest(zig), "actual pinned toolchain probe")
    actual_target = target or "x86_64-linux-musl"
    binary = parent / ("program.exe" if "windows" in actual_target else "program")
    require(build.get("target") == actual_target
            and build.get("command") == {"program": str(zig), "args": ["cc", "-std=c17", "-fno-strict-aliasing", "-target", actual_target,
                "-O2", "-s", "-I", str(parent), str(parent / "main.c"), "-o", str(binary)]}
            and build.get("artifact_path") == str(binary), "actual default-release backend command")
    artifact(session, build)
    # Preserve every emitted raw source/probe/binary, including extra profiles
    # produced by verify but not requested by this original manifest entry.
    for path in sorted(parent.rglob("*")):
        if path.is_file():
            session.read(path)
    return report, by_id, parent, record


def sanitizer_case(session, compiler, zig, role, entry, details):
    if session.platform != "linux" or driver.host_key() != "x86_64-linux":
        raise Outcome("not_run", "original sanitizer capability assertions require x86_64 Linux")
    requested = entry["sanitizer_profiles"]
    insist(isinstance(requested, list) and requested and len(set(requested)) == len(requested)
           and all(p in ("address+undefined", "thread") for p in requested), "invalid original sanitizer profiles")
    insist(entry.get("sanitize_mode") in (None, "separate-artifacts"), "invalid sanitize_mode")
    program = SUITE / entry["file"]
    report, checks, parent, record = verification(session, compiler, zig, program, role + "-" + entry["id"],
                                                  sanitize=True, runtime_timeout=runtime_limit(entry), timeout=600)
    ids = ["address-undefined" if name == "address+undefined" else name for name in requested]
    details["sanitizer_profiles"] = [profile(session, checks[name], zig, parent, entry=entry) for name in ids]
    identities = [p["artifact"] for p in details["sanitizer_profiles"] if "artifact" in p]
    require(len(identities) == len(set(identities)), "sanitizer profiles reused application artifact")
    unavailable = [p["id"] + ": " + p["reason"] for p in details["sanitizer_profiles"] if p["status"] == "unsupported"]
    if unavailable:
        raise Outcome("unsupported", "; ".join(unavailable))


def report_case(session, compiler, zig, role, entry, details):
    path = SUITE / entry["file"]
    fixture = read_json(path.read_bytes())
    require(same_json(fixture["setup"], entry["setup"]) and same_json(fixture["expect"], entry["expected_report"]), "original report fixture/manifest agree")
    program = (path.parent / fixture["setup"]["program"]).resolve()
    label = role + "-" + entry["id"]
    if entry["id"] in ("T-GA1", "T-GA2"):
        record, out, err = session.command(label + "-allocations", [compiler, "allocations", "demo", "--file", program, "--json"], timeout=120)
        report = read_json(out)
        insist(record["exit_code"] == 0 and err == b"" and report.get("schema") == "yavo-allocations/1"
               and report.get("source_sha256") == support.digest(program)
               and report.get("subject") == fixture["expect"]["subject"] and report.get("status") == fixture["expect"]["status"]
               and isinstance(report.get("operations"), list), "allocation report differs from original contract")
        details["allocation_status"] = report["status"]
        return
    if session.platform != "linux" or driver.host_key() != "x86_64-linux":
        raise Outcome("not_run", "original report scenario requires the x86_64 Linux runner")
    report, checks, parent, record = verification(session, compiler, zig, program, label,
                                                  sanitize=entry["id"] == "T-R2", target="x86_64-windows-gnu",
                                                  timeout=360 if entry["id"] == "T-R2" else 120)
    build, tests = checks["build"], checks["tests"]
    windows = artifact(session, build)
    insist(build.get("target") == "x86_64-windows-gnu" and build.get("ran_on") == "x86_64-linux-gnu"
           and windows.startswith(b"MZ"), "actual Windows PE cross-build required")
    insist(tests.get("target") == "x86_64-windows-gnu" and tests.get("status") == "not_run"
           and tests.get("ran_on") is None and tests.get("artifact") == build["artifact"]
           and record["exit_code"] == 5 and report.get("overall") == "not_verified", "missing Windows execution must prevent verification")
    details["foreign_artifact"] = build["artifact"]
    details["foreign_execution"] = "not_run"
    if entry["id"] == "T-R2":
        values = [v for v in checks.values() if v.get("name") == "sanitizers"]
        require(len(values) == 2 and {v["id"] for v in values} == {"address-undefined", "thread"}, "separate sanitizer profiles")
        details["sanitizer_profiles"] = []
        original_runtime = next(r for r in read_json((SUITE / "MANIFEST.json").read_bytes()) if r["id"] == "T-N2")
        for value in values:
            result = profile(session, value, zig, parent, entry=original_runtime)
            details["sanitizer_profiles"].append(result)
            if result["status"] != "unsupported":
                insist(value["status"] == "passed" and type(value.get("exit_code")) is int and value["exit_code"] == 0
                       and value["artifact"] != build["artifact"] and artifact(session, value) != windows,
                       "native sanitizer cannot supply Windows execution evidence")
        unavailable = [p["id"] + ": " + p["reason"] for p in details["sanitizer_profiles"] if p["status"] == "unsupported"]
        if unavailable:
            raise Outcome("unsupported", "; ".join(unavailable))


def classify(session, compiler, zig, role, entry, superseded):
    details = {}
    try:
        kind = entry["kind"]
        if kind.startswith("fix-"):
            fix_case(session, compiler, role, entry, details)
        elif kind == "report":
            report_case(session, compiler, zig, role, entry, details)
        else:
            _, errors = check(session, compiler, SUITE / entry["file"], role + "-" + entry["id"] + "-check")
            supported_diagnostics(errors)
            if kind == "check-fail":
                insist(errors == diagnostic_keys(entry["diagnostics"], errors_only=True), "original ERROR code/line set differs")
            else:
                insist(not errors, "original valid program was rejected")
                if kind.startswith("run-"):
                    if "platforms" in entry:
                        allowed = entry["platforms"]
                        insist(isinstance(allowed, list) and allowed and all(type(v) is str for v in allowed), "invalid platform metadata")
                        if PLATFORMS[session.platform] not in allowed:
                            raise Outcome("not_run", "original platform requirement: " + ", ".join(allowed))
                    details["native_products"] = run_native(session, compiler, zig, role, entry)
                    if "sanitizer_profiles" in entry:
                        sanitizer_case(session, compiler, zig, role, entry, details)
                    else:
                        insist(entry.get("sanitize_mode") is None, "sanitize_mode requires sanitizer_profiles")
        status, reason = "pass", ""
    except Outcome as outcome:
        status, reason = outcome.status, outcome.reason
    if entry["id"] in superseded:
        if status == "pass":
            status, reason = "wrong", "listed as superseded but still meets its original expectation"
        else:
            details["original_judgment"] = {"status": status, "reason": reason}
            status, reason = "superseded", superseded[entry["id"]]
    return {"id": entry["id"], "role": role, "kind": entry["kind"], "phase": entry["phase"],
            "category": entry["category"], "status": status, "reason": reason, "details": details}


def baseline_partition(rows, baseline, platform, host):
    deferred = set()
    if platform != "linux" or host != "x86_64-linux":
        deferred.add("T-R1")
    if platform == "win32":
        deferred.add("T-S3")
    result = {}
    for role in STAGES:
        values = [r for r in rows if r["role"] == role]
        passing = {r["id"] for r in values if r["status"] == "pass"}
        deferred_rows = {r["id"] for r in values if r["id"] in deferred and r["status"] == "not_run"}
        missing = sorted((baseline - deferred) - passing)
        require(deferred_rows == deferred, "platform-deferred baseline must stay explicitly not_run")
        result[role] = {"original_baseline": len(baseline), "applicable": len(baseline - deferred),
                        "passing": len((baseline - deferred) & passing), "regressions": missing,
                        "platform_deferred": sorted(deferred)}
    return result


def external_sanitizers(session, stages, gcc, manifest):
    require(session.platform == "linux" and driver.host_key() == "x86_64-linux", "external GCC sanitizers require x86_64 Linux")
    record, out, err = session.command("gcc-version", [gcc, "--version"], timeout=30)
    require(record["exit_code"] == 0 and err == b"" and b"Free Software Foundation" in out, "actual external GCC identity")
    directory = session.directory(session.work / "external-sanitizers")
    control = session.file(directory / "control.c", csv_sanitize.CONTROL.encode())
    binary = directory / "control"
    flags = list(csv_sanitize.FLAGS)
    record, out, err = session.command("gcc-control-build", [gcc, *flags, control, "-o", binary], timeout=120)
    require(record["exit_code"] == 0 and out == err == b"", "external GCC capability build")
    session.read(binary)
    settings = {"ASAN_OPTIONS": "halt_on_error=1:detect_leaks=1", "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1"}
    for name, args, marker in (("clean", [], None), ("address", ["a"], b"AddressSanitizer: heap-use-after-free"),
                               ("undefined", ["u"], b"runtime error: signed integer overflow")):
        record, out, err = session.command("gcc-control-" + name, [binary, *args], timeout=10, extra=settings)
        require((record["exit_code"] == 0 and out == b"9\n" and err == b"") if marker is None
                else (record["exit_code"] > 0 and marker in err), "external GCC demonstrated " + name)
    by_id = {r["id"]: r for r in manifest}
    products = []
    for role, _compiler in stages:
        for case, original in (("T-GR9", "T-GR9"), ("T-P3", "T-P3"), ("T-R2", "T-N2")):
            label = "gcc-" + role + "-" + case
            cfile = session.work / "cases" / (role + "-" + original) / "debug/fixture.c"
            session.read(cfile)
            binary = directory / label
            record, out, err = session.command(label + "-build", [gcc, *flags, "-I", ROOT / "compiler/runtime", cfile, "-lm", "-o", binary], timeout=120)
            require(record["exit_code"] == 0 and out == err == b"", "external GCC original program build")
            session.read(binary)
            record, out, err = session.command(label + "-run", [binary], timeout=runtime_limit(by_id[original]), extra=settings)
            judge_runtime(by_id[original], record["exit_code"], out, err)
            products.append({"role": role, "case": case, "runtime_fixture": original, "status": "passed",
                             "profile": "external-gcc-address-undefined", "artifact": support.identity(binary)})
    return {"status": "passed", "compiler": support.identity(gcc), "controls": ["clean", "address", "undefined"],
            "products": products, "scope": "Independent Linux GCC ASan/UBSan; does not replace original pinned-toolchain or TSan classifications."}


def evaluate(session, stages, zig, manifest, baseline, superseded, gcc=None, progress=None):
    archive_inputs(session)
    rows = []
    for role, compiler in stages:
        for entry in manifest:
            rows.append(classify(session, compiler, zig, role, entry, superseded))
            if progress is not None:
                progress(rows)
    require(len(rows) == 258, "complete 129 cases for each frontend")
    ratchet = baseline_partition(rows, baseline, session.platform, driver.host_key())
    extra = external_sanitizers(session, stages, gcc, manifest) if gcc is not None else {
        "status": "not_requested", "scope": "Optional independent Linux GCC profile; original verify probes are still required by their manifest entries."}
    session.finish()
    counts = {role: dict(sorted(Counter(r["status"] for r in rows if r["role"] == role).items())) for role in STAGES}
    failed = any(r["status"] == "wrong" for r in rows) or any(r["regressions"] for r in ratchet.values())
    return {"cases": rows, "classification_counts": counts, "baseline": ratchet, "external_sanitizers": extra,
            "passed": not failed, "native_runs": sum(len(r["details"].get("native_products", [])) for r in rows),
            "commands_count": len(session.commands)}


def produce(options):
    manifest, baseline, superseded, bound = frozen_inputs()
    stages, upstream, before = qualify(options.bootstrap_output, bound, options.selfhost_preflight)
    zig, version, archive_hash = support.locked_zig()
    driver.bind(bound, zig)
    if upstream is not None:
        require(upstream["zig"]["path"] == str(zig) and upstream["zig"]["sha256"] == support.digest(zig), "qualified locked Zig")
    gcc = None
    if options.sanitizers:
        path = options.gcc or shutil.which("gcc")
        require(path is not None, "--sanitizers requires actual external GCC")
        gcc = Path(path).resolve()
        driver.bind(bound, gcc)
    require(options.gcc is None or options.sanitizers, "--gcc needs --sanitizers")
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output)).resolve()
    common = overrides(work, zig)
    for folder in (work / "empty-caches/global", work / "empty-caches/local"):
        folder.mkdir(parents=True)
    session = Session(work, common)
    formal = options.selfhost_preflight is None
    report = {"schema": SCHEMA, "status": "running", "formal": formal, "reference_mode": "frozen-fixtures",
              "work": str(work), "platform": sys.platform, "host": driver.host_key(),
              "freeze_sha256": FREEZE_SHA256, "probes_sha256": PROBES_SHA256,
              "compilers": [{"role": role, **support.identity(path)} for role, path in stages],
              "zig": support.identity(zig), "zig_version": version, "zig_archive_sha256": archive_hash,
              "gcc": None if gcc is None else support.identity(gcc), "bootstrap": upstream,
              "source_free_before": before, "source_free_after": None, "inputs": bound,
              "environment_overrides": common, "commands": session.commands, "artifacts": session.artifacts}
    def save(rows=None):
        if rows is not None:
            report["cases"] = rows
        support.save(work / "receipt.json", report)
        support.save(output / "receipt.json", report)
    save()
    try:
        report.update(evaluate(session, stages, zig, manifest, baseline, superseded, gcc, save))
        require(all(support.digest(path) == sha for path, sha in bound.items()), "bound input changed during actual execution")
        after = core_environment.inspect(ROOT, os.environ, require_source_free=True) if formal else None
        require(before == after, "source-free environment changed")
        report["source_free_after"] = after
        report["status"] = ("passed" if formal else "development-passed") if report["passed"] else "failed"
    except (OSError, ValueError, KeyError, TypeError, Outcome) as error:
        report.update(status="failed", error=str(error))
    save()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--selfhost-preflight", type=Path, nargs=2, metavar=("STAGE1", "STAGE2"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sanitizers", action="store_true")
    parser.add_argument("--gcc", type=Path)
    args = parser.parse_args()
    try:
        report = produce(args)
    except (OSError, ValueError, KeyError, TypeError, Outcome) as error:
        print(json.dumps({"schema": SCHEMA, "status": "failed", "error": str(error)}))
        return 1
    print(json.dumps({k: report.get(k) for k in ("schema", "status", "formal", "work", "classification_counts", "baseline", "native_runs", "commands_count", "error")}))
    return 0 if report["status"] in ("passed", "development-passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

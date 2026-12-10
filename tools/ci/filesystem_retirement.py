#!/usr/bin/env python3
"""Preserve all original fs_create_new/system runtime assertions on both frontends.

Every filesystem observation and command is retained. The same frozen scenario
protocol can be replayed from a tape without executing programs or touching its
recorded paths. File bytes are copied into the tape before later mutations.
"""
from concurrent.futures import ThreadPoolExecutor
import argparse
import ast
import base64
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import threading

import core_environment
import csv_support as support
import selfhost_driver as driver

ROOT = support.ROOT
FIXTURES = ROOT / "selfhost/tests/filesystem104"
MANIFEST_SHA256 = "c4e46afa24b70efc6cb875da8b507d78208dfebb75b65c8b57c18a52a4b959c2"
SCHEMA = "yavo-filesystem-retirement/1"
FLAGS = {"debug": ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O0", "-g"],
         "release": ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s"]}


def require(value, message):
    if not value:
        raise ValueError("filesystem retirement: " + message)


def dependency_paths():
    """Bind the local Python import closure, including function-local imports."""
    pending = [Path(__file__), ROOT / "tools/ci/filesystem_retirement_receipt.py",
               ROOT / "tools/ci/windows_support.py", ROOT / "selfhost/bootstrap.py"]  # Explicit-path lazy dependencies.
    found = set()
    while pending:
        path = pending.pop().resolve()
        if path in found:
            continue
        found.add(path)
        for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
            names = [v.name for v in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            for name in names:
                relative = Path(*name.split(".")).with_suffix(".py")
                for folder in (ROOT / "tools/ci", ROOT / "tools/seed", ROOT / "selfhost"):
                    candidate = folder / relative
                    if candidate.is_file() and candidate.resolve() not in found:
                        pending.append(candidate)
    return sorted(found)


def frozen_inputs():
    require(support.digest(FIXTURES / "manifest.json") == MANIFEST_SHA256, "frozen manifest changed")
    manifest = json.loads((FIXTURES / "manifest.json").read_bytes())
    bound = {}
    for row in manifest["inputs"]:
        path = FIXTURES / row["file"]
        require(path.stat().st_size == row["bytes"] and support.digest(path) == row["sha256"], row["file"])
        bound[str(path)] = row["sha256"]
    for path in [FIXTURES / "manifest.json", ROOT / "compiler/runtime/yavo_rt.h",
                 ROOT / "compiler/toolchain.lock", *dependency_paths()]:
        bound[str(path)] = support.digest(path)
    return manifest, bound


def completed_tree(record, code, platform):
    require(type(code) is int and type(record.get("exit_code")) is int and record["exit_code"] == code
            and record.get("timed_out") is False and record.get("launch_error") is None,
            "strict command completion")
    tree = record.get("process_tree")
    require(isinstance(tree, dict) and tree.get("complete") is True
            and tree.get("termination_requested") is False and tree.get("leader_exited_before_cleanup") is True,
            "complete process tree")
    if platform == "win32":
        require(tree.get("kind") == "win32-job" and tree.get("created_suspended") is True
                and tree.get("attached_before_resume") is True and tree.get("kill_on_job_close") is True
                and tree.get("breakaway_allowed") is False, "owned Windows job")
        for phase in ("before_cleanup", "after_cleanup"):
            accounting = tree.get(phase)
            require(isinstance(accounting, dict) and all(type(accounting.get(key)) is int and accounting[key] >= 0
                    for key in ("total_processes", "active_processes", "terminated_processes"))
                    and accounting["active_processes"] == 0 and accounting["total_processes"] >= 1
                    and accounting["terminated_processes"] <= accounting["total_processes"],
                    "Windows job has active processes or invalid accounting")
    else:
        require(platform in ("linux", "darwin") and tree.get("kind") == "posix-session-process-group"
                and tree.get("leader_pid_reserved_until_cleanup") is True
                and type(tree.get("group_id")) is int and tree["group_id"] > 0, "owned POSIX process group")
        for phase in ("before_cleanup", "after_cleanup"):
            members = tree.get(phase)
            require(isinstance(members, list) and all(isinstance(item, dict)
                    and type(item.get("pid")) is int and item["pid"] > 0
                    and isinstance(item.get("state"), str) and item["state"][:1] in ("Z", "X")
                    for item in members), "process group has live members or invalid states")


def command_evidence(record, directory, logical, argv, cwd, overrides, code, platform,
                     *, stdin=None, timeout=60, root=None):
    """Validate raw command and complete stream identities without executing."""
    directory, logical = Path(directory), Path(logical)
    boundary = Path(root or directory).resolve()
    require(directory.is_dir() and not directory.is_symlink()
            and directory.resolve().is_relative_to(boundary), "regular command directory")
    def regular(path):
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(boundary),
                "regular command evidence file")
    raw = directory / "command.json"
    regular(raw)
    require(record == json.loads(raw.read_bytes()) and record["argv"] == list(map(str, argv))
            and record["cwd"] == str(cwd) and record["environment"] == overrides
            and type(record.get("timeout_seconds")) in (int, float)
            and record["timeout_seconds"] == timeout and "output_redirections" not in record,
            "raw command identity")
    completed_tree(record, code, platform)
    def payload(name):
        path = directory / (name + ".bin")
        regular(path)
        data = path.read_bytes()
        identity = record[name]
        require(isinstance(identity, dict) and type(identity.get("bytes")) is int
                and identity == {"path": str(logical / (name + ".bin")),
                                 "bytes": len(data), "sha256": support.sha(data)}, "complete " + name + " identity")
        return data
    streams = [payload("stdout"), payload("stderr")]
    if stdin is None:
        require(record["stdin"] == {"kind": "devnull"}, "DEVNULL protocol")
    else:
        require(payload("stdin") == stdin, "stdin bytes")
    return streams


class Tape:
    def __init__(self, directory, environment=None, *, replay=False, logical=None, platform=None):
        self.directory = Path(directory)
        self.work = Path(logical) if logical else self.directory
        self.environment = environment or {}
        self.replay, self.platform = replay, platform or sys.platform
        self.events, self.index, self.commands = [], 0, 0
        if replay:
            self.events = json.loads((self.directory / "tape.json").read_bytes())
        else:
            self.directory.mkdir(parents=True)

    def physical(self, path):
        path = Path(path)
        return self.directory / path.relative_to(self.work) if path.is_relative_to(self.work) else path

    def event(self, op, args, action):
        arguments = json.loads(json.dumps(args))
        if self.replay:
            require(self.index < len(self.events), "missing tape event " + op)
            row = self.events[self.index]
            require(row["op"] == op and row["args"] == arguments, "changed operation " + str(self.index) + " " + op)
            result = row["result"]
        else:
            result = action()
            self.events.append({"op": op, "args": arguments, "result": result})
            support.save(self.directory / "tape.json", self.events)
        self.index += 1
        return result

    def mkdir(self, path):
        self.event("mkdir", [str(path)], lambda: self.physical(path).mkdir())

    def write(self, path, data):
        def action():
            self.physical(path).write_bytes(data)
            return None
        self.event("write", [str(path), data.hex()], action)

    def link(self, source, dest, symbolic=False):
        def action():
            (os.symlink if symbolic else os.link)(source, dest)
        self.event("symlink" if symbolic else "hardlink", [str(source), str(dest)], action)

    def read(self, path):
        number = self.index
        def action():
            data = self.physical(path).read_bytes()
            copy = self.directory / "observations" / (str(number) + ".bin")
            copy.parent.mkdir(exist_ok=True)
            copy.write_bytes(data)
            return {"copy": copy.relative_to(self.directory).as_posix(), "bytes": len(data), "sha256": support.sha(data)}
        row = self.event("read", [str(path)], action)
        require(row["copy"] == "observations/" + str(number) + ".bin", "file observation path")
        copy = self.directory / row["copy"]
        require(not copy.is_symlink() and copy.resolve().is_relative_to(self.directory.resolve()), "regular observation file")
        data = copy.read_bytes()
        require(type(row["bytes"]) is int and len(data) == row["bytes"]
                and support.sha(data) == row["sha256"], "raw file observation")
        return data

    def exists(self, path):
        value = self.event("exists", [str(path)], lambda: self.physical(path).exists())
        require(type(value) is bool, "exists observation type")
        return value

    def mode(self, path):
        value = self.event("mode", [str(path)], lambda: stat.S_IMODE(self.physical(path).stat().st_mode))
        require(type(value) is int and 0 <= value <= 0o7777, "file mode observation type")
        return value

    def readlink(self, path):
        return self.event("readlink", [str(path)], lambda: os.readlink(self.physical(path)))

    def unlink(self, path):
        self.event("unlink", [str(path)], lambda: self.physical(path).unlink())

    def call(self, label, argv, *, stdout=b"", stderr=b"", code=0, stdin=None, environment=None, unchecked=False):
        environment = environment or {}
        spec = {k: {"bytes": v.hex()} if isinstance(v, bytes) else v for k, v in environment.items()}
        overrides = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"}
        overrides.update({k: v for k, v in environment.items() if isinstance(v, str)})
        actual = dict(self.environment)
        for key, value in environment.items():
            if value is None:
                actual.pop(key, None)
            elif isinstance(value, bytes):
                actual[key] = os.fsdecode(value)
        argv = list(map(str, argv))
        directory = self.directory / "commands" / label
        args = {"label": label, "argv": argv, "environment": spec, "stdin_hex": None if stdin is None else stdin.hex()}
        def action():
            record, _out, _err = support.execute(argv, directory, self.work, actual, overrides, 60, stdin=stdin)
            return record
        row = self.event("command", args, action)
        values = command_evidence(row, directory, self.work / "commands" / label, argv,
                                  self.work, overrides, code, self.platform, stdin=stdin, root=self.directory)
        self.commands += 1
        if not unchecked:
            require(values == [stdout, stderr], "frozen streams " + label)
        else:
            require(values[1] == stderr, "frozen stderr " + label)
        return values[0]

    def parallel(self, label, calls):
        # Each participant owns its tape. Start is barrier synchronized; result
        # ordering is by writer identity, independent of scheduling and winner.
        barrier = threading.Barrier(len(calls)) if not self.replay else None
        def invoke(index):
            child = Tape(self.directory / label / str(index), self.environment, replay=self.replay,
                         logical=self.work / label / str(index), platform=self.platform)
            if barrier:
                barrier.wait(timeout=15)
            args, environment = calls[index]
            value = child.call("run", args, environment=environment, unchecked=True)
            child.finish()
            return value
        if self.replay:
            outputs = [invoke(i) for i in range(len(calls))]
        else:
            with ThreadPoolExecutor(max_workers=len(calls)) as executor:
                outputs = list(executor.map(invoke, range(len(calls))))
        self.event("parallel", [label, len(calls)], lambda: None)
        self.commands += len(calls)
        return outputs

    def finish(self):
        require(self.index == len(self.events), "extra unconsumed tape operations")
        expected = {row["args"]["label"] for row in self.events if row["op"] == "command"}
        command_dir = self.directory / "commands"
        actual = {p.name for p in command_dir.iterdir()} if command_dir.exists() else set()
        require(actual == expected, "raw command inventory differs from tape")


def scenarios(tape, programs, helper, host):
    root, posix = tape.work, tape.platform != "win32"
    exclusive, system, concurrent = (programs[x] for x in ("exclusive", "system", "concurrent"))
    def content(mode):
        return ("汉🙂\0tail\n" + mode).encode()
    def fs(label, path, mode, expected):
        tape.call("exclusive-" + label, [exclusive, path, mode], stdout=expected)
    def call(label, args, expected=b"", **kwargs):
        return tape.call(label, [system, *args], stdout=expected, **kwargs)
    path = root / "新文件-é.txt"
    fs("create", path, "created", b"ok\n")
    require(tape.read(path) == content("created"), "UTF-8 and embedded NUL bytes")
    fs("replace", path, "replacement", b"io\n")
    fs("repeat", path, "repeat-error", b"io\n" * 64)
    require(tape.read(path) == content("created"), "failed create did not truncate")
    empty = root / "empty.txt"
    fs("empty", empty, "empty", b"ok\n")
    require(tape.read(empty) == b"", "empty file")
    fs("directory", root, "directory", b"io\n")
    fs("missing", root / "missing-parent/file.txt", "missing", b"io\n")
    require(not tape.exists(root / "missing-parent"), "missing parent was not created")
    fs("nul", root / "nul-prefix.txt", "nul-path", b"invalid-path\n")
    require(not tape.exists(root / "nul-prefix.txt"), "embedded NUL prefix was not created")
    source = root / "source.yv"
    original = (FIXTURES / "exclusive.yv").read_bytes()
    tape.write(source, original)
    fs("source", source, "direct", b"io\n")
    tape.mkdir(root / "sub")
    fs("dotdot", root / "sub/../source.yv", "dot-dot", b"io\n")
    fs("dot", str(root) + os.sep + "." + os.sep + "source.yv", "dot", b"io\n")
    hard = root / "hard-link.yv"
    tape.link(source, hard)
    fs("hard", hard, "hard-link", b"io\n")
    require(tape.read(hard) == original, "hard link original bytes")
    if posix:
        link = root / "symbolic-link.yv"
        tape.link(source, link, True)
        fs("symbolic", link, "symlink", b"io\n")
        require(tape.readlink(link) == str(source) and tape.read(link) == original, "symbolic alias intact")
        absent, dangling = root / "absent-target.yv", root / "dangling-link.yv"
        tape.link(absent, dangling, True)
        fs("dangling", dangling, "dangling", b"io\n")
        require(tape.readlink(dangling) == str(absent) and not tape.exists(absent), "dangling link remains existing entry")
        parent = root / "parent-link"
        tape.link(root, parent, True)
        fs("parent", parent / "source.yv", "parent-symlink", b"io\n")
    require(tape.read(source) == original, "source preserved after all aliases")
    shared = root / "shared.txt"
    outcomes = tape.parallel("creators", [([exclusive, shared, "writer-" + str(i)], {}) for i in range(8)])
    winners = [i for i, value in enumerate(outcomes) if value == b"ok\n"]
    require(len(winners) == 1 and all(v in (b"ok\n", b"io\n") for v in outcomes), "exactly one of eight writers wins")
    require(tape.read(shared) == content("writer-" + str(winners[0])), "exclusive winner owns exact file bytes")

    name = "YAVO_SYSTEM49_VALUE"
    for index, value in enumerate((None, "", "汉字 é 🙂", "a=b=c")):
        expected = "fallback\0tail" if value is None else value
        call("env-" + str(index), ["env", name], ("value:" + expected + "\n" + host + "\n").encode(), environment={name: value})
    for index, value in enumerate(("", "bad=name")):
        call("env-name-" + str(index), ["env", value], ("invalid\n" + host + "\n").encode())
    call("env-nul", ["env-nul"], b"invalid\n")
    if posix:
        call("env-invalid-utf8", ["env", name], ("utf8:2\n" + host + "\n").encode(), environment={name: b"ab\xff"})
    parent = root / "parent 汉 space"
    tape.mkdir(parent)
    outputs = tape.parallel("temporary", [([system, "temp", parent, "prefix-"], {}) for _ in range(8)])
    dirs = [Path(out.decode().rstrip("\n")) for out in outputs]
    require(len(set(dirs)) == 8 and all(p.parent == parent and p.name.startswith("prefix-") for p in dirs), "eight unique temporary directories")
    for index, directory in enumerate(dirs):
        require(tape.exists(directory), "temporary directory exists")
        if posix:
            require(tape.mode(directory) == 0o700, "private temporary directory mode")
        file = directory / "data.txt"
        tape.write(file, b"keep")
        label = "temp-" + str(index)
        call(label + "-nonempty", ["dir", directory], b"io\n")
        require(tape.read(file) == b"keep", "nonempty directory was not removed")
        call(label + "-wrong-kind", ["file", directory], b"io\n")
        call(label + "-file", ["file", file], b"ok\n")
        call(label + "-file-absent", ["file", file], b"io\n")
        call(label + "-dir", ["dir", directory], b"ok\n")
        require(not tape.exists(directory), "explicit empty directory removal")
        call(label + "-dir-absent", ["dir", directory], b"io\n")
    for index, prefix in enumerate(("", "../escape", "space prefix", "汉")):
        call("temp-invalid-" + str(index), ["temp", parent, prefix], b"invalid\n")
    call("temp-empty-parent", ["temp", "", "x"], b"invalid\n")
    call("temp-missing-parent", ["temp", parent / "absent", "x"], b"io\n")
    call("nul-paths", ["nul-paths"], b"invalid\n")
    first, second, hard = root / "file 汉.txt", root / "other.txt", root / "hard.txt"
    tape.write(first, b"same"); tape.write(second, b"same"); tape.link(first, hard)
    for label, left, right, expected in (("self", first, first, True), ("hard", first, hard, True),
            ("distinct", first, second, False), ("absent", first, root / "absent", False),
            ("not-dir", first / "not-dir", first, False), ("directory", root, root / ".", True)):
        call("same-" + label, ["same", left, right], (str(expected).lower() + "\n").encode())
    call("empty-paths", ["empty-paths"], b"false\n")
    if posix:
        link, cycle = root / "link.txt", root / "cycle"
        tape.link(first, link, True)
        call("same-symbolic", ["same", first, link], b"true\n")
        call("unlink-symbolic", ["file", link], b"ok\n")
        require(tape.read(first) == b"same", "removing link preserves target")
        tape.link(cycle, cycle, True)
        call("same-cycle", ["same", cycle, first], b"io\n")
    values = ["", "a b", "tab\there", '"', "\\", "tail\\", 'x\\"y', "汉字🙂", ";$(touch no-shell)", "a\nb"]
    lines = "".join(str(len(value.encode())) + ":" + value.encode().hex() + "\n" for value in values).encode()
    call("process-argv", ["run", helper, *values], lines + b"status:0\n", stderr=b"helper-stderr\n")
    call("process-diagnostics", ["diagnostics", helper, *values], b"status:0\n", stderr=lines + b"helper-stderr\n")
    for code in (37, 127):
        call("process-status-" + str(code), ["run", helper, "exit" + str(code)], ("status:" + str(code) + "\n").encode())
    call("process-native-status", ["run", helper, "signal" if posix else "wide-status"], b"status:-15\n" if posix else b"status:4045620583\n")
    for mode in ("nul-arg", "nul-program"):
        call(mode, [mode, helper], b"invalid\n")
    call("empty-program", ["run", ""], b"invalid\n")
    call("missing-program", ["repeat", root / "not-installed"], b"io\n" * 64)
    call("no-path-search", ["run", helper.name], b"io\n", environment={"PATH": str(helper.parent)})
    call("stdin-inheritance", ["run", helper, "stdin"], b"6100620a\nstatus:0\n", stdin=b"a\0b\n")
    tape.call("concurrent-launch", [concurrent, helper, root / "ready.txt"], stdout=b"fast-child\nslow-child\njoined\n")
    if posix:
        for name in ("symbolic-link.yv", "dangling-link.yv", "parent-link", "cycle"):
            tape.unlink(root / name)
    # Snapshots above preserve every alias assertion. Remove the extra hard-link
    # names so the portable container consists only of regular file members.
    for name in ("hard-link.yv", "hard.txt"):
        tape.unlink(root / name)
    tape.finish()
    return {"commands": tape.commands, "operations": len(tape.events), "exclusive_writers": 8, "temporary_creators": 8}


def qualify(options):
    manifest, bound = frozen_inputs()
    output = options.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    report = {"schema": SCHEMA, "status": "running", "formal": options.bootstrap_output is not None,
              "reference_mode": "frozen-fixtures", "platform": sys.platform, "host": driver.host_key(),
              "work": str(work), "manifest_sha256": MANIFEST_SHA256, "builds": [], "runs": [], "rejects": []}
    support.save(output / "receipt.json", report)
    try:
        if options.bootstrap_output:
            before = core_environment.inspect(ROOT, os.environ, require_source_free=True)
            stages, upstream = driver.bootstrap_drivers(options.bootstrap_output, bound)
            require("full_fixtures" in upstream, "complete Full bootstrap required")
            report.update(bootstrap=upstream, source_free_before=before)
        else:
            stages = list(zip(("stage1", "stage2"), [p.resolve() for p in options.selfhost_preflight]))
            report["qualification"] = "unqualified-development"
        zig, version, _locked = support.locked_zig()
        if options.bootstrap_output:
            require(upstream["zig"]["path"] == str(zig) and upstream["zig"]["sha256"] == support.digest(zig), "qualified locked Zig")
        report["compilers"] = [{"role": role, **support.identity(p)} for role, p in stages]
        report["zig"] = support.identity(zig)
        for _, p in stages:
            bound[str(p)] = support.digest(p)
        bound[str(zig)] = support.digest(zig)
        environment = dict(os.environ)
        for name in ("YAVO_CC", "YAVO_SYSTEM49_VALUE"):
            environment.pop(name, None)
        common = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1", "ZIG_GLOBAL_CACHE_DIR": str(work / "empty-caches/global"),
                  "ZIG_LOCAL_CACHE_DIR": str(work / "empty-caches/local")}
        def build(label, argv, artifact):
            record, out, err = support.execute(argv, work / "commands" / label, ROOT, environment, common, 300)
            report["builds"].append({"id": label, "command": record, "binary": support.identity(artifact) if artifact.is_file() else None})
            command_evidence(record, work / "commands" / label, work / "commands" / label,
                             argv, ROOT, common, 0, sys.platform, timeout=300, root=work)
            require(not out and not err and artifact.is_file(), "build " + label)
        helper_dir = work / "native 汉 space"; helper_dir.mkdir()
        helper = helper_dir / ("child" + driver.EXE)
        build("helper", [zig, "cc", *FLAGS["debug"], FIXTURES / "helper.c", "-o", helper, *(["-municode"] if sys.platform == "win32" else [])], helper)
        for role, compiler in stages:
            for row in manifest["inputs"]:
                if "expected_diagnostic" not in row:
                    continue
                label = role + "-" + row["file"]
                record, out, err = support.execute([compiler, "check", FIXTURES / row["file"], "--json"], work / "commands" / label,
                                                  ROOT, environment, {"PATH": "", "YAVO_ALLOC_CHECK": "1"}, 60)
                command_evidence(record, work / "commands" / label, work / "commands" / label,
                                 [compiler, "check", FIXTURES / row["file"], "--json"], ROOT,
                                 {"PATH": "", "YAVO_ALLOC_CHECK": "1"}, 1, sys.platform, root=work)
                require(row["expected_diagnostic"].encode() in out and not err, "original system signature " + label)
                report["rejects"].append({"id": label, "command": record})
            generated = {}
            for slug in ("exclusive", "system", "concurrent"):
                path = work / (role + "-" + slug + ".c")
                build(role + "-" + slug + "-emit", [compiler, "emit-c", FIXTURES / (slug + ".yv"), "-o", path], path)
                generated[slug] = path
                if role == "stage2":
                    require(path.read_bytes() == (work / ("stage1-" + slug + ".c")).read_bytes(), "two frontend C bytes " + slug)
            for mode in FLAGS:
                products = {}
                for slug, source in generated.items():
                    binary = work / (role + "-" + mode + "-" + slug + driver.EXE)
                    build(role + "-" + mode + "-" + slug, [zig, "cc", *FLAGS[mode], "-I", ROOT / "compiler/runtime", source, "-o", binary], binary)
                    products[slug] = binary
                directory = work / (role + "-" + mode)
                tape = Tape(directory, environment)
                counts = scenarios(tape, products, helper, report["host"])
                report["runs"].append({"role": role, "mode": mode, "directory": str(directory), "products": {k: support.identity(v) for k, v in products.items()}, "counts": counts})
                support.save(output / "receipt.json", report)
        report["inputs"] = bound
        require(all(Path(p).is_file() and support.digest(p) == h for p, h in bound.items()), "bound input changed")
        if options.bootstrap_output:
            report["source_free_after"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
            require(report["source_free_after"] == report["source_free_before"], "source-free environment changed")
        report["status"] = "passed" if options.bootstrap_output else "development-passed"
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        report.update(status="failed", error=str(error))
    support.save(work / "receipt.json", report)
    support.save(output / "receipt.json", report)
    print(json.dumps({k: report[k] for k in ("status", "error") if k in report}), flush=True)
    return 0 if report["status"] in ("passed", "development-passed") else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--bootstrap-output", type=Path)
    mode.add_argument("--selfhost-preflight", type=Path, nargs=2)
    parser.add_argument("--output", type=Path, required=True)
    return qualify(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Retain historical execution/stdlib probes using two qualified Rust-free frontends."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True
import core_environment
import csv_support as support
import selfhost_digest
import selfhost_driver as driver

ROOT = support.ROOT
FIXTURES = ROOT / "selfhost/tests/execution104"
FREEZE_SHA256 = "bacee563791678d91557845444ad59ba5daa71e30fab25cc21375f53efc46d45"
CACHE_FIXTURE = ROOT / "tools/ci/execution104_cache.json"
CACHE_FIXTURE_SHA256 = "409b5e77cd37d5b963b396e8f7cae275d3221bdd66315bc68b678706d020f940"
PROCESS_TESTS = ROOT / "tools/ci/rust-retirement-originals/source-units/process.tests.txt"
PROCESS_TESTS_SHA256 = "a159443d2a9bb10b804b848c53089ce0417b9766e62c66e907c436adffc0e420"
EXE = ".exe" if os.name == "nt" else ""
SCHEMA = "yavo-execution-retirement/1"
DEFAULT = ROOT / "compiler/target/ci/execution-retirement"
SANITIZER_MARKERS = (b"AddressSanitizer", b"ThreadSanitizer", b"UndefinedBehaviorSanitizer",
                     b"runtime error:", b"ubsan_rt", b"LeakSanitizer")
REMOVE_ENV = ("YAVO_CC", "YAVO_ALLOC_CHECK", "YAVO_CACHE_DIR", "YAVO_CACHE_TRACE",
              "LD_PRELOAD", "LD_LIBRARY_PATH", "CFLAGS", "CPPFLAGS", "LDFLAGS",
              "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH")

# Observable payloads/deadlines from 82ed325 compiler/src/process.rs. The Rust
# libtest stdout prefix is absent; the production executor captures files.
PROCESS_FIXTURE = b'''from pathlib import Path
import os
import subprocess
import sys
import threading
import time

def emit(fd, payload):
    while payload:
        count = os.write(fd, payload)
        if count <= 0:
            raise OSError("write made no progress")
        payload = payload[count:]

mode = sys.argv[1]
if mode == "dual":
    errors = []
    def stdout():
        try:
            emit(1, b"X" * 1048576)
        except BaseException as error:
            errors.append(error)
    writer = threading.Thread(target=stdout)
    writer.start()
    emit(2, b"Y" * 1048576)
    writer.join()
    if errors:
        raise errors[0]
elif mode == "parent":
    marker = Path(sys.argv[2])
    subprocess.Popen([sys.executable, __file__, "child", str(marker)])
    while not marker.is_file():
        time.sleep(0.001)
elif mode == "child":
    emit(1, b"child ready\\n")
    # Publish readiness only after the complete stdout write succeeded.
    Path(sys.argv[2]).write_text(str(os.getpid()) + "\\n", encoding="ascii")
    time.sleep(30)
else:
    raise ValueError("unknown fixture")
'''


def require(condition, detail):
    if not condition:
        raise ValueError("execution retirement: " + detail)


def frozen_inputs(bound):
    require(support.digest(PROCESS_TESTS) == PROCESS_TESTS_SHA256
            and PROCESS_TESTS.stat().st_size == 4588, "original process unit-test module changed")
    driver.bind(bound, PROCESS_TESTS)
    freeze_path = FIXTURES / "freeze.json"
    require(support.digest(freeze_path) == FREEZE_SHA256, "frozen input inventory changed")
    freeze = json.loads(freeze_path.read_bytes())
    driver.bind(bound, freeze_path)
    for name, item in freeze["files"].items():
        path = FIXTURES / name
        require(path.is_file() and not path.is_symlink() and path.parent == FIXTURES
                and support.digest(path) == item["sha256"] and path.stat().st_size == item["bytes"],
                "frozen fixture differs: " + name)
        driver.bind(bound, path)
    original = json.loads((FIXTURES / "originals.json").read_bytes())
    require(original["commit"] == freeze["original_commit"] == "82ed3252026e240abb584697727308b5bb95c954",
            "original commit differs")
    for row in original["fixtures"]:
        require(freeze["files"][row["file"]] == {k: row[k] for k in ("bytes", "sha256")},
                "original fixture binding differs")
    require(support.digest(CACHE_FIXTURE) == CACHE_FIXTURE_SHA256, "cache source/contract freeze changed")
    driver.bind(bound, CACHE_FIXTURE)
    original["cache"] = json.loads(CACHE_FIXTURE.read_bytes())
    require(original["cache"]["original_sha256"] == original["original_files"]["compiler/tests/build_cache.rs"]["sha256"]
            and all(support.sha(v["text"].encode()) == v["sha256"] for v in original["cache"]["sources"].values()),
            "cache original source binding differs")
    for name, item in original["cache"]["current_contract_origins"].items():
        path = ROOT / name
        require(path.stat().st_size == item["bytes"] and support.digest(path) == item["sha256"],
                "accepted output publication contract changed")
        driver.bind(bound, path)
    return freeze, original


def qualified(bootstrap_output, bound):
    before = core_environment.inspect(ROOT, os.environ, require_source_free=True)
    stages, zig, upstream = selfhost_digest.complete_producer(bootstrap_output, bound, frozen=True)
    locked, version, archive_hash = support.locked_zig()
    require(zig == locked and driver.bind(bound, zig) == support.identity(locked), "qualified Zig differs")
    return dict(stages), zig, version, archive_hash, upstream, before


def environment(work, zig):
    return {"LC_ALL": "C", "YAVO_NO_CACHE": "1", "YAVO_HOME": str(zig.parents[2]),
            "ZIG_GLOBAL_CACHE_DIR": str(work / "empty-caches/zig-global"),
            "ZIG_LOCAL_CACHE_DIR": str(work / "empty-caches/zig-local"),
            **{key: str(work / "empty-caches/temporary") for key in ("TMPDIR", "TEMP", "TMP")}}


def check_tree(record, *, orphan=False, descendants=0):
    tree = record.get("process_tree", {})
    require(tree.get("complete") is True, "command tree did not quiesce")
    if os.name == "posix":
        require(tree.get("kind") == "posix-session-process-group"
                and tree.get("leader_pid_reserved_until_cleanup") is True
                and type(tree.get("group_id")) is int and tree["group_id"] > 0
                and all(x["state"][:1] in ("Z", "X") for x in tree["after_cleanup"]),
                "POSIX group completion evidence")
        if descendants:
            live = [x for x in tree["before_cleanup"] if x["pid"] != tree["group_id"]
                    and x["state"][:1] not in ("Z", "X")]
            require(len(live) >= descendants, "missing live descendant evidence")
    else:
        require(tree.get("kind") == "win32-job" and tree.get("created_suspended") is True
                and tree.get("attached_before_resume") is True and tree.get("breakaway_allowed") is False
                and tree.get("kill_on_job_close") is True and tree["after_cleanup"]["active_processes"] == 0,
                "Win32 job completion evidence")
        if descendants:
            require(tree["before_cleanup"]["active_processes"] >= descendants
                    and tree["after_cleanup"]["total_processes"] >= descendants + 1,
                    "missing retained job descendant evidence")
    if orphan:
        require(tree.get("leader_exited_before_cleanup") is True and tree.get("termination_requested") is True,
                "parent-exited cleanup was not exercised")


def judge(record, out, err, wanted):
    require(record["launch_error"] is None and type(record["exit_code"]) is int, "command did not start/reap")
    timed_out = wanted.get("timed_out", False)
    require(record["timed_out"] is timed_out, "deadline classification differs")
    code = wanted.get("exit")
    if code == "nonzero":
        require(record["exit_code"] != 0, "unsuccessful exit lost")
    elif code is not None:
        require(record["exit_code"] == code, "exit differs: " + str(record["exit_code"]) + " != " + str(code))
    if "stdout" in wanted:
        require(out == wanted["stdout"].encode(), "stdout differs")
    if "stderr" in wanted:
        require(err == wanted["stderr"].encode(), "stderr differs")
    if "stdout_repeat" in wanted:
        require(out == wanted["stdout_repeat"][0].encode() * wanted["stdout_repeat"][1], "large stdout differs")
    if "stderr_repeat" in wanted:
        require(err == wanted["stderr_repeat"][0].encode() * wanted["stderr_repeat"][1], "large stderr differs")
    for name, data in (("stdout", out), ("stderr", err)):
        for marker in wanted.get(name + "_contains", []):
            require(marker.encode() in data, name + " marker absent: " + marker)
    if "panic" in wanted:
        require(record["exit_code"] == 101 and b"yavo panic [" + wanted["panic"].encode() + b"] at " in err,
                "panic category differs")
    if "stderr_code" in wanted:
        require(err.startswith(b"yavo: " + wanted["stderr_code"].encode() + b": ")
                and len(err.splitlines()) == 1, "startup diagnostic differs")
    if wanted.get("semantic", False):
        out.decode("utf-8", "strict")
        err.decode("utf-8", "strict")
        require(not any(marker in out or marker in err for marker in SANITIZER_MARKERS), "unexpected sanitizer diagnostic")
    if "maximum_elapsed_seconds" in wanted:
        require(0 < record["elapsed_seconds"] < wanted["maximum_elapsed_seconds"], "deadline exceeded cleanup bound")
    check_tree(record, orphan=wanted.get("orphan", False), descendants=wanted.get("descendants", 0))


class Live:
    live = True

    def __init__(self, work, report, bound, env):
        self.work, self.report, self.bound, self.env = work, report, bound, env
        self.base = report["environment_overrides"]
        self.labels = []

    def file(self, name, payload):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        self.artifact(name, path)
        return path

    def artifact(self, name, path):
        item = driver.bind(self.bound, path)
        self.report["artifacts"][name] = item
        return item

    def invoke(self, label, argv, timeout, cwd, overrides, stdin=None, stdout_redirect=None):
        return support.execute(argv, self.work / "commands" / label, cwd, self.env, overrides,
                               timeout, stdin=stdin, stdout_redirect=stdout_redirect)

    def command(self, label, argv, wanted, timeout=30, cwd=None, overrides=None, stdin=None,
                stdout_redirect=None, existing=None):
        require(label not in self.labels, "duplicate command label")
        self.labels.append(label)
        cwd = cwd or self.work
        actual = dict(self.base, **(overrides or {}))
        record, out, err = existing or self.invoke(label, argv, timeout, cwd, actual, stdin, stdout_redirect)
        row = {"id": label, "command": record, "expected": wanted, "passed": False}
        self.report["commands"].append(row)
        try:
            judge(record, out, err, wanted)
        except (ValueError, UnicodeError) as error:
            row["failure"] = str(error)
            raise ValueError(label + ": " + str(error)) from error
        row["passed"] = True
        return record, out, err

    def stable(self, label, paths):
        before = [support.identity(p) for p in paths]
        begin = time.monotonic()
        time.sleep(0.15)
        end = time.monotonic()
        after = [support.identity(p) for p in paths]
        require(before == after, "descendant output changed after return")
        self.report["stability"][label] = {"before": before, "after": after,
                                           "observed_seconds": end - begin}


def exercise_cache(ops, role, compiler, original):
    """Original generic behavior, adapted explicitly to the same-output contract."""
    sources = {k: v["text"].encode() for k, v in original["cache"]["sources"].items()}
    root = ops.work / role / "cache-contracts"
    trace = re.compile(rb"^yavo: build cache (hit|miss) ([0-9a-f]{64})$", re.MULTILINE)
    keys = []
    final_sources = {}

    def phase(group, name, files, wanted_cache, *, mode="release", extra=None, wanted_out=None,
              target=None, failure=False, cache_override=None, prepare=None):
        place = root / group
        local = place / "phases" / name
        if ops.live:
            place.mkdir(parents=True, exist_ok=True)
            (place / "cache").mkdir(exist_ok=True)
        for filename, data in files.items():
            ops.file(str((local / "source" / filename).relative_to(ops.work)), data)
            if ops.live:
                (place / filename).write_bytes(data)
            final_sources[place / filename] = data
        output = place / ("program" + EXE)
        if prepare is not None:
            ops.file(str((local / "old-program.bin").relative_to(ops.work)), prepare)
            if ops.live:
                output.write_bytes(prepare)
        cfile = local / "export.c"
        label = role + "-cache-" + name
        overrides = {"YAVO_NO_CACHE": "0", "YAVO_CACHE_TRACE": "1",
                     "YAVO_CACHE_DIR": str(cache_override or (place / "cache")), **(extra or {})}
        argv = [compiler, "build", place / "main.yv", "-o", output, "--emit-c", cfile]
        if mode == "release":
            argv.append("--release")
        if target:
            argv.extend(["--target", target])
        record, _, err = ops.command(label + "-build", argv, {"exit": "nonzero" if failure else 0, "stdout": ""},
                                     timeout=support.backend_build_timeout(ops.report["platform"], 180), overrides=overrides)
        matches = trace.findall(err)
        require([x[0].decode() for x in matches] == ([] if wanted_cache is None else [wanted_cache]),
                label + " cache classification differs")
        if matches:
            key = matches[0][1].decode()
        else:
            key = None
        ops.artifact(str(cfile.relative_to(ops.work)), cfile)
        snapshot = local / ("program" + EXE)
        require(failure or output.is_file(), "successful build did not produce a binary")
        if ops.live and output.is_file():
            shutil.copyfile(output, snapshot)
            snapshot.chmod(0o700)
        if output.is_file():
            ops.artifact(str(snapshot.relative_to(ops.work)), snapshot)
        if failure:
            # buildemit83 explicitly accepts a partial binary after the linker
            # starts; only the C export and temporary cleanup persist as current
            # obligations. Retain the original old-binary assertion as history.
            require(cfile.stat().st_size > 0, "failed backend lost the C export")
            observed = {"output_present": output.is_file(),
                        "legacy_old_binary_retained": output.is_file() and output.read_bytes() == prepare}
            ops.file(str((local / "output-effect.json").relative_to(ops.work)),
                     (json.dumps(observed, sort_keys=True) + "\n").encode())
            if output.is_file():
                require(snapshot.read_bytes() == output.read_bytes(), "failed output effect snapshot differs")
            else:
                require(not snapshot.exists(), "missing failed output has a spurious snapshot")
        elif wanted_out is not None:
            wanted = {"exit": 0, "stdout": wanted_out, "stderr": "", "semantic": True}
            if name.startswith("panic-"):
                wanted = {"exit": 101, "stdout": "", "stderr_contains": [wanted_out], "semantic": True}
            ops.command(label + "-run", [snapshot], wanted)
        if os.name == "nt" and mode == "debug" and not target and not failure:
            symbols = output.with_suffix(".pdb")
            snapshot_symbols = local / "program.pdb"
            if ops.live:
                shutil.copyfile(symbols, snapshot_symbols)
            ops.artifact(str(snapshot_symbols.relative_to(ops.work)), snapshot_symbols)
        require(not any((ops.work / "empty-caches/temporary").iterdir()) if ops.live else True,
                "backend writer temporary storage remained")
        ops.file(str((local / "writer-storage-after.json").relative_to(ops.work)),
                 (json.dumps({"directory": str(ops.work / "empty-caches/temporary"), "entries": []}, sort_keys=True) + "\n").encode())
        return key

    program = {"main.yv": sources["program"]}
    keys.append(phase("keys", "key-release", program, "miss", wanted_out="one\n"))
    keys.append(phase("keys", "key-debug", program, "miss", mode="debug", wanted_out="one\n"))
    keys.append(phase("keys", "key-allocation", program, "miss", extra={"YAVO_ALLOC_CHECK": "1"}, wanted_out="one\n"))
    phase("keys", "cross-target-bypass", program, None, target="aarch64-linux-musl")
    keys.append(phase("keys", "key-code-edit", {"main.yv": sources["code_changed"]}, "miss", wanted_out="two\n"))
    require(len(set(keys)) == 4 and None not in keys, "code/mode/allocation keys were not separated")
    module = {"main.yv": sources["module_main"], "maths.yv": sources["module_one"]}
    first = phase("module", "module-cold", module, "miss", wanted_out="1\n")
    hit = phase("module", "module-hit", module, "hit", wanted_out="1\n")
    changed = phase("module", "module-edit", {"main.yv": sources["module_main"], "maths.yv": sources["module_two"]},
                    "miss", wanted_out="2\n")
    require(first == hit and changed != first, "module edit key did not invalidate")
    first = phase("panic", "panic-original", {"main.yv": sources["panic"]}, "miss", wanted_out="main.yv:2:")
    moved = phase("panic", "panic-moved", {"main.yv": sources["panic_moved"]}, "miss", wanted_out="main.yv:3:")
    require(first != moved, "moved panic source did not change key")
    phase("failure", "failed-backend", program, "miss", failure=True, prepare=b"previous output",
          extra={"ZIG_LIB_DIR": str(root / "missing-zig-library")})
    no_cache = root / "cache-must-not-exist"
    phase("disabled", "disabled", program, None, extra={"YAVO_NO_CACHE": "1"},
          cache_override=no_cache, wanted_out="one\n")
    require(not no_cache.exists(), "disabled cache was created")
    blocker = ops.file(str((root / "cache-is-a-file").relative_to(ops.work)), b"x")
    phase("blocked", "unusable-cache", program, "miss", cache_override=blocker, wanted_out="one\n")
    require(blocker.read_bytes() == b"x", "unusable cache blocker was overwritten")
    for path, data in final_sources.items():
        require(path.read_bytes() == data, "final mutable source snapshot differs")
        ops.artifact(str(path.relative_to(ops.work)), path)


def exercise(ops, stages, zig, python, version, freeze, original):
    work = ops.work
    fixed = work / "inputs/execution104"
    for name in ["freeze.json", *freeze["files"]]:
        ops.file("inputs/execution104/" + name, (FIXTURES / name).read_bytes())
    ops.file("inputs/execution104/cache_contracts.json", CACHE_FIXTURE.read_bytes())
    runtime = ops.file("inputs/runtime/yavo_rt.h", (ROOT / "compiler/runtime/yavo_rt.h").read_bytes()).parent
    for name in ("execution_retirement.py", "execution_retirement_receipt.py", "csv_support.py", "windows_support.py"):
        ops.file("inputs/runner/" + name, (ROOT / "tools/ci" / name).read_bytes())
    probe = fixed / "harness_probe.py"
    process_probe = ops.file("inputs/process-unit-fixture.py", PROCESS_FIXTURE)
    ops.file("inputs/process-original-tests.txt", PROCESS_TESTS.read_bytes())
    expectations = original["expectations"]
    h = expectations["harness"]
    ops.command("harness-large", [python, probe, "large"], {
        "exit": 0, "stdout_repeat": [h["stdout_byte"], h["each_stream_bytes"]],
        "stderr_repeat": [h["stderr_byte"], h["each_stream_bytes"]]}, timeout=5)
    ops.command("harness-original-dual", [python, process_probe, "dual"], {
        "exit": 0, "stdout_repeat": ["X", 1048576], "stderr_repeat": ["Y", 1048576]}, timeout=10)
    ops.command("harness-deadline", [python, probe, "sleep"], {
        "exit": "nonzero", "timed_out": True, "stdout": "", "stderr": "",
        "maximum_elapsed_seconds": h["maximum_elapsed_seconds"]}, timeout=h["deadline_seconds"])
    ops.command("harness-exit", [python, probe, "exit"], {"exit": h["nonzero_exit"], "stdout": "", "stderr": ""}, timeout=3)
    ops.command("harness-file-stdin", [python, probe, "input"], {
        "exit": 0, "stdout": h["stdout"], "stderr": h["stderr"]}, stdin=h["stdin"].encode())
    destination = work / "redirected-output.bin"
    record, _, _ = ops.command("harness-file-stdout", [python, probe, "input"], {
        "exit": 0, "stdout": "", "stderr": h["stderr"]}, stdin=h["stdin"].encode(), stdout_redirect=destination)
    support.validate_output_redirections(record, {"stdout": "file"})
    require(destination.read_bytes() == h["stdout"].encode(), "redirected file output differs")
    ops.artifact("redirected-output.bin", destination)
    ops.command("harness-finite-descendant", [python, probe, "finite-parent"], {
        "exit": 0, "stdout": "parent-exit\nchild-complete\n", "stderr": "child-error-stream\n"}, timeout=5)

    orphan_root = work / "orphan-pids"
    if ops.live:
        orphan_root.mkdir()
    # Run an independently owned group concurrently. It must outlive the killed
    # descendant group and finish normally, proving cleanup is not a global kill.
    unrelated_argv = [python, probe, "unrelated"]
    holder = {}
    def unrelated():
        try:
            holder["result"] = ops.invoke("harness-unrelated", unrelated_argv, 5, work, ops.base)
        except BaseException as error:
            holder["error"] = error
    worker = threading.Thread(target=unrelated) if ops.live else None
    if worker:
        worker.start()
    try:
        ops.command("harness-orphan-grandchild", [python, probe, "orphan-parent", orphan_root], {
            "exit": 0, "timed_out": True, "orphan": True, "descendants": 2,
            "stdout_contains": ["parent-exit\n", "branch-stdout\n", "leaf-stdout\n"],
            "stderr_contains": ["branch-stderr\n", "leaf-stderr\n"], "maximum_elapsed_seconds": 4}, timeout=1)
        ops.stable("harness-orphan-grandchild", [work / "commands/harness-orphan-grandchild" / (s + ".bin")
                                                 for s in ("stdout", "stderr")])
    finally:
        if worker:
            worker.join(15)
            require(not worker.is_alive(), "unrelated control did not finish")
    if "error" in holder:
        raise holder["error"]
    ops.command("harness-unrelated", unrelated_argv, {
        "exit": 0, "stdout": "unrelated-alive\n", "stderr": ""}, timeout=5, existing=holder.get("result"))
    for mode in ("orphan-parent", "branch", "leaf"):
        path = orphan_root / (mode + ".pid")
        require(path.read_text().strip().isdigit(), "missing process identity")
        ops.artifact("orphan-pids/" + mode + ".pid", path)
    if os.name == "posix":
        ops.command("harness-original-parent-exit", ["/bin/sh", "-c", "sleep 5 & printf '%s\\n' \"$!\"; exit 0"], {
            "exit": 0, "timed_out": True, "orphan": True, "descendants": 1,
            "stderr": "", "maximum_elapsed_seconds": 3}, timeout=h["posix_parent_exit_deadline_seconds"])
        ready = work / "original-pipe-holder.pid"
        record, _, _ = ops.command("harness-original-pipe-holder", [python, process_probe, "parent", ready], {
            "exit": 0, "timed_out": True, "orphan": True, "descendants": 1,
            "stdout": "child ready\n", "stderr": "", "maximum_elapsed_seconds": 3}, timeout=0.5)
        child = int(ready.read_text(encoding="ascii").strip())
        require(child > 0 and child != record["process_tree"]["group_id"]
                and child in [x["pid"] for x in record["process_tree"]["before_cleanup"]],
                "original child-ready identity was not observed before cleanup")
        ops.artifact("original-pipe-holder.pid", ready)
        ops.stable("harness-original-pipe-holder", [work / "commands/harness-original-pipe-holder" / (s + ".bin")
                                                    for s in ("stdout", "stderr")])

    def build(label, source, mode="debug", extra=()):
        binary = work / "programs" / (label + EXE)
        if ops.live:
            binary.parent.mkdir(exist_ok=True)
        flags = ["-std=c17", "-fno-strict-aliasing", "-O0" if mode == "debug" else "-O2", *extra]
        ops.command(label + "-build", [zig, "cc", *flags, "-I", runtime, "-I", fixed, source, "-o", binary], {"exit": 0},
                    timeout=support.backend_build_timeout(ops.report["platform"], 120))
        ops.artifact("programs/" + label + EXE, binary)
        return binary

    bridge = build("signal-bridge", fixed / "signal_bridge.c") if os.name == "posix" else None
    generated_hashes = {}
    sources = [r["file"] for r in original["fixtures"] if r["file"].endswith(".yv")]
    for role, compiler in stages.items():
        generated = {}
        for name in sources:
            cfile = work / role / (Path(name).stem + ".c")
            if ops.live:
                cfile.parent.mkdir(exist_ok=True)
            ops.command(role + "-" + Path(name).stem + "-emit", [compiler, "emit-c", fixed / name, "-o", cfile],
                        {"exit": 0, "stdout": "", "stderr": ""}, timeout=120, overrides={"PATH": ""})
            generated[name] = cfile
            item = ops.artifact(role + "/" + cfile.name, cfile)
            generated_hashes.setdefault(name, []).append(item["sha256"])
        stack = build(role + "-stack", generated["stack.yv"])
        ops.command(role + "-stack", [stack], {**expectations["stack"], "semantic": True})
        ops.command(role + "-stack-driver", [compiler, "run", fixed / "stack.yv"], {
            **expectations["stack"], "semantic": True}, timeout=120)
        loop = build(role + "-deadline", generated["deadline.yv"])
        ops.command(role + "-deadline", [loop], {"exit": "nonzero", "timed_out": True,
            "stdout": "", "stderr": "", "maximum_elapsed_seconds": 3}, timeout=expectations["deadline"]["seconds"])
        for mode in expectations["allocation"]["modes"]:
            for case in expectations["allocation"]["cases"]:
                label = role + "-allocation-" + mode + "-" + str(case["fail_at"])
                source = generated["allocation.yv"]
                if case["fail_at"]:
                    payload = ('#define YV_TEST_FAIL_AT ' + str(case["fail_at"]) + 'ULL\n#include "fault_alloc.h"\n#include "'
                               + source.as_posix() + '"\n').encode()
                    source = ops.file("wrappers/" + label + ".c", payload)
                binary = build(label, source, mode)
                args = [bytes.fromhex(x).decode() for x in case["args_hex"]]
                wanted = {k: v for k, v in case.items() if k not in ("fail_at", "args_hex")}
                ops.command(label, [binary, *args], {**wanted, "semantic": True})
            if os.name == "posix":
                label = role + "-native-argv-" + mode
                binary = build(label, generated["native_argv.yv"], mode)
                ops.command(label + "-control", [binary], {"exit": 0, "stdout": "main ran\n", "stderr": "", "semantic": True})
                case = expectations["invalid_argv"]
                ops.command(label, [binary, *[bytes.fromhex(x) for x in case["args_hex"]]], {
                    "exit": case["exit"], "stdout": case["stdout"], "stderr_code": case["stderr_code"], "semantic": True})
        stdlib_binaries = {}
        for name in ("read_all.yv", "read_line.yv", "files.yv", "args.yv"):
            stdlib_binaries[name] = build(role + "-stdlib-" + Path(name).stem, generated[name], extra=("-DYV_ALLOC_CHECK",))
        for case in expectations["stdlib_io"]["cases"]:
            if os.name not in case.get("platforms", [os.name]):
                continue
            label = role + "-stdlib-" + case["id"]
            cwd = work / "stdlib-cases" / label
            if ops.live:
                cwd.mkdir(parents=True)
            for name, payload in case.get("files", {}).items():
                ops.file("stdlib-cases/" + label + "/" + name, bytes.fromhex(payload))
            args = [bytes.fromhex(x) for x in case["args_hex"]]
            if os.name != "posix" or "stderr_code" not in case:
                args = [x.decode() for x in args]
            wanted = {k: case[k] for k in ("exit", "stdout", "stderr", "stderr_code") if k in case}
            ops.command(label, [stdlib_binaries[case["source"]], *args], {**wanted, "semantic": True},
                        cwd=cwd, stdin=bytes.fromhex(case["stdin_hex"]))
            for name, payload in case.get("produced_files", {}).items():
                path = cwd / name
                require(path.read_bytes() == bytes.fromhex(payload), "file round-trip bytes differ")
                ops.artifact("stdlib-cases/" + label + "/" + name, path)
        if os.name == "posix":
            spin = build(role + "-spin", generated["spin.yv"])
            ops.command(role + "-signal-native", [python, fixed / "cpu_limit.py", spin], {
                "exit": -int(signal.SIGXCPU), "stdout": "", "stderr": "", "semantic": True}, timeout=5)
            home = work / role / "signal-home"
            target = home / "toolchains" / ("zig-" + driver.host_key() + "-" + version) / "zig"
            ops.file(str(target.relative_to(work)), bridge.read_bytes())
            if ops.live:
                target.chmod(0o700)
            backend_log = work / role / "signal-backend-argv.bin"
            child_log = work / role / "signal-child.txt"
            overrides = {"YAVO_HOME": str(home), "YAVO_EXECUTION104_ZIG_VERSION": version,
                         "YAVO_EXECUTION104_BACKEND_ARGV": str(backend_log),
                         "YAVO_EXECUTION104_CHILD": str(child_log), "YAVO_EXECUTION104_SPIN": str(spin)}
            ops.command(role + "-signal-driver", [compiler, "run", fixed / "spin.yv"], {
                "exit": expectations["signal"]["driver_exit"], "stdout": "",
                "stderr": expectations["signal"]["driver_stderr"], "semantic": True}, timeout=15, overrides=overrides)
            ops.artifact(role + "/signal-backend-argv.bin", backend_log)
            ops.artifact(role + "/signal-child.txt", child_log)
            require(child_log.read_bytes() == ("rlimit_cpu=1,2\nprogram=" + str(spin) + "\n").encode(), "signal child did not exec real built spin")
            backend_args = backend_log.read_bytes().split(b"\0")
            require(backend_args[-1] == b"" and backend_args[0] == os.fsencode(target)
                    and backend_args[1] == b"cc" and b"-o" in backend_args and b"-O0" in backend_args,
                    "controlled backend was not called")
        exercise_cache(ops, role, compiler, original)
    require(all(len(v) == 2 and len(set(v)) == 1 for v in generated_hashes.values()), "frontend C differs")
    return generated_hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    args = parser.parse_args()
    output = args.output.resolve()
    require(output not in (args.bootstrap_output.resolve(), args.bootstrap_output.resolve().parent), "output overlaps bootstrap")
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    report = {"schema": SCHEMA, "status": "running", "formal": True, "reference_mode": "frozen-fixtures",
              "work": str(work), "commands": [], "artifacts": {}, "stability": {},
              "platform": sys.platform, "environment_removed": list(REMOVE_ENV),
              "limits": ["POSIX containment covers the original session process group; explicitly detached sessions/groups are outside this contract.",
                         "Windows uses a non-breakaway Job attached before the suspended child is resumed; active-process count must become zero.",
                         "Current driver signal output follows driverjson81: 128+N and empty stderr. The old message and shared run-cache setup are historical."]}
    bound = {}
    try:
        freeze, original = frozen_inputs(bound)
        stages, zig, version, archive_hash, upstream, before = qualified(args.bootstrap_output, bound)
        python = Path(sys.executable).resolve()
        report.update(producers={r: driver.bind(bound, p) for r, p in stages.items()},
                      toolchain={"zig": driver.bind(bound, zig), "version": version, "locked_archive": archive_hash},
                      python=driver.bind(bound, python), bootstrap=upstream, source_free_before=before,
                      frozen_input_sha256=FREEZE_SHA256, environment_overrides=environment(work, zig))
        for suffix in ("zig-global", "zig-local", "temporary"):
            (work / "empty-caches" / suffix).mkdir(parents=True)
        env = dict(os.environ)
        for key in REMOVE_ENV:
            env.pop(key, None)
        ops = Live(work, report, bound, env)
        report["generated_c_by_source"] = exercise(ops, stages, zig, python, version, freeze, original)
        report["source_free_after"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
        require(before == report["source_free_after"], "source-free environment changed")
        require(all(support.digest(Path(p)) == value for p, value in bound.items()), "bound input changed")
        report.update(status="passed", complete_inventory=True, execution_count=len(report["commands"]),
                      inputs_unchanged=True, bound_inputs=bound)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        report.update(status="failed", error=str(error), bound_inputs=bound)
    finally:
        shutil.rmtree(work / "empty-caches", ignore_errors=True)
        support.save(work / "receipt.json", report)
        support.save(output / "receipt.json", report)
    print(json.dumps({"status": report["status"], "execution_count": len(report["commands"]),
                      "receipt": str(output / "receipt.json"), "error": report.get("error")}, ensure_ascii=False))
    return int(report["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())

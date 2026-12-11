"""Shared frozen-oracle, byte matching and process-tree execution for CSV gates."""
from __future__ import annotations

import base64
import copy
from contextlib import ExitStack
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import signal
import stat
import subprocess
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "examples/csv-check"
TESTS = APP / "tests"
CONTROLS = ROOT / "examples/test-summary/tests"
HEADER = "file\tcolumns\trows\tbytes\n"
USAGE = "Usage: yavo-csv-check [--] [FILE...]\n"
_WINDOWS_SUPPORT = None


def _windows_support():
    """Load our sibling dependency even when this file is loaded by absolute path."""
    global _WINDOWS_SUPPORT
    if _WINDOWS_SUPPORT is None:
        path = Path(__file__).with_name("windows_support.py")
        spec = importlib.util.spec_from_file_location("csv_windows_support", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _WINDOWS_SUPPORT = module
    return _WINDOWS_SUPPORT


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    with Path(path).open("rb") as source:
        state = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b""):
            state.update(block)
    return state.hexdigest()


def identity(path):
    path = Path(path).resolve()
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": digest(path)}


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def backend_build_timeout(host_platform, normal_seconds):
    """Give cold Windows native builds time without changing program deadlines."""
    if host_platform not in ("linux", "darwin", "win32") or type(normal_seconds) is not int or normal_seconds <= 0:
        raise ValueError("invalid native backend build deadline")
    return max(normal_seconds, 300) if host_platform == "win32" else normal_seconds


def _payload(value):
    if "text" in value:
        return value["text"].encode("utf-8")
    return base64.b64decode(value["base64"], validate=True)


def _spelling(value, absolute_root=None):
    if not value.startswith("@abs:") or absolute_root is None:
        return value
    root = Path(absolute_root).resolve()
    path = (root / value[len("@abs:"):]).resolve()
    if not path.is_relative_to(root):
        raise ValueError("absolute fixture escapes its isolated root")
    return str(path)


def load_case(case, absolute_root=None):
    args = [_spelling(value, absolute_root) for value in case["args"]]
    contents = {_spelling(item["path"], absolute_root):
                None if item.get("directory") else _payload(item) for item in case["files"]}
    wanted = copy.deepcopy(case["expected"])
    for row in wanted.get("rows") or []:
        row[0] = _spelling(row[0], absolute_root)
    for event in wanted["diagnostics"]:
        if "path" in event:
            event["path"] = _spelling(event["path"], absolute_root)
    return args, contents, _payload(case["stdin"]), wanted


def frozen_oracle():
    paths = {"spec": APP / "SPEC.md", "cases": TESTS / "cases.json",
             "oracle": TESTS / "oracle.py", "freeze": TESTS / "oracle-freeze.json"}
    bound = {str(path.resolve()): digest(path) for path in paths.values()}
    freeze = json.loads(paths["freeze"].read_text(encoding="utf-8"))
    manifest = json.loads(paths["cases"].read_text(encoding="utf-8"))
    for name in ("spec", "cases", "oracle"):
        if freeze[name + "_sha256"] != bound[str(paths[name].resolve())]:
            raise ValueError("frozen oracle identity changed: " + name)
    if manifest["spec_sha256"] != freeze["spec_sha256"]:
        raise ValueError("case contract identity differs")
    cases = manifest["cases"]
    if not cases or len(cases) != freeze["case_count"]:
        raise ValueError("frozen case count differs")
    if len({item["id"] for item in cases}) != len(cases):
        raise ValueError("duplicate scenario id")
    spec = importlib.util.spec_from_file_location("csv_contract_oracle", paths["oracle"])
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    for case in cases:
        args, contents, stdin, wanted = load_case(case)
        got = oracle.evaluate(args, contents, stdin, case.get("stdin_error", False))
        if got != wanted:
            raise ValueError("manual expectation disagrees with independent oracle: " + case["id"])
    review = {"status": "pass", "scenarios": len(cases), "case_count": len(cases),
              "manual_expected_match": True, "cases_sha256": freeze["cases_sha256"],
              "oracle_sha256": freeze["oracle_sha256"], "spec_sha256": freeze["spec_sha256"],
              "applicable": sum(os.name in case.get("platforms", [os.name]) for case in cases)}
    return cases, bound, review


def input_identities(include_app=True):
    files = [Path(__file__).resolve(), Path(__file__).with_name("windows_support.py").resolve(),
             APP / "SPEC.md", TESTS / "cases.json",
             TESTS / "oracle.py", TESTS / "oracle-freeze.json",
             ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock",
             ROOT / "tools/ci/test_summary.py",
             *[CONTROLS / name for name in ("exit_check.h", "cleanup_clean.c", "cleanup_leak.c")]]
    for name in ("tools/ci/csv_check.py", "tools/ci/csv_sanitize.py", "selfhost/csv_application.py", "selfhost/csv_frozen_application.py",
                 "selfhost/tests/applications/data-stderr.json", "tools/ci/csv_receipt.py"):
        path = ROOT / name
        if path.is_file():
            files.append(path)
    if include_app:
        files.extend(sorted(APP.glob("*.yv")))
    return {str(path.resolve()): digest(path) for path in files}


def cache_environment(directory, enabled):
    cache = directory / "caches"
    paths = {name: cache / name for name in ("yavo", "zig-global", "zig-local", "temporary")}
    for path in paths.values():
        path.mkdir(parents=True)
        if any(path.iterdir()):
            raise ValueError("build cache is not initially empty")
    overrides = {"YAVO_ALLOC_CHECK": "1", "YAVO_CACHE_DIR": str(paths["yavo"]),
                 "ZIG_GLOBAL_CACHE_DIR": str(paths["zig-global"]),
                 "ZIG_LOCAL_CACHE_DIR": str(paths["zig-local"]),
                 "TMPDIR": str(paths["temporary"]), "TMP": str(paths["temporary"]),
                 "TEMP": str(paths["temporary"])}
    if enabled:
        overrides["YAVO_CACHE_TRACE"] = "1"
    else:
        overrides.update(YAVO_NO_CACHE="1", YAVO_NO_PCH="1")
    return overrides


def locked_zig():
    values = {}
    for line in (ROOT / "compiler/toolchain.lock").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64",
            "aarch64": "aarch64"}.get(platform.machine().lower())
    system = {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}.get(platform.system())
    host = str(arch) + "-" + str(system)
    if host not in values:
        raise ValueError("host has no locked Zig toolchain: " + host)
    tool_home = Path(os.environ["YAVO_HOME"]) if os.environ.get("YAVO_HOME") else Path.home() / ".yavo"
    path = tool_home / "toolchains" / ("zig-" + host + "-" + values["zig_version"])
    path /= "zig.exe" if os.name == "nt" else "zig"
    if not path.is_file():
        raise ValueError("locked Zig is not installed; automatic download forbidden: " + str(path))
    return path.resolve(), values["zig_version"], values[host]


def escape_path(value):
    return value.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def expected_stdout(wanted):
    if wanted.get("help"):
        return USAGE.encode("utf-8")
    if wanted["rows"] is None:
        return b""
    rows = [HEADER]
    for path, columns, count, size in wanted["rows"]:
        rows.append(escape_path(path) + "\t" + "\t".join(str(n) for n in (columns, count, size)) + "\n")
    return "".join(rows).encode("utf-8")


def stderr_matches(data, wanted):
    events = wanted["diagnostics"]
    if not events:
        return data == b""
    if len(events) != 1 or not data.endswith(b"\n"):
        return False
    lines = data[:-1].split(b"\n")
    event = events[0]
    if event["code"] == "ECLI_USAGE":
        if len(lines) != 2 or lines[1] != USAGE.rstrip("\n").encode("utf-8"):
            return False
        prefix = b"ECLI_USAGE: "
    else:
        if len(lines) != 1:
            return False
        prefix = escape_path(event["path"])
        if "line" in event:
            prefix += ":" + str(event["line"]) + ":" + str(event["column"])
        prefix = (prefix + ": " + event["code"] + ": ").encode("utf-8")
    if not lines[0].startswith(prefix):
        return False
    try:
        explanation = lines[0][len(prefix):].decode("utf-8", errors="strict")
    except UnicodeError:
        return False
    return bool(explanation.strip()) and "\r" not in explanation


def materialize(case, directory, contents, absolute_root=None):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    written = []
    for source in case["files"]:
        spelling = _spelling(source["path"], absolute_root)
        if source["path"].startswith("@abs:"):
            if absolute_root is None:
                raise ValueError("absolute fixture needs a stable isolated root")
            root = Path(absolute_root).resolve()
            path = Path(spelling)
        else:
            root = directory
            path = (directory / source["path"]).resolve()
        if not path.is_relative_to(root):
            raise ValueError("fixture escapes its isolated directory")
        path.parent.mkdir(parents=True, exist_ok=True)
        if source.get("directory"):
            path.mkdir(exist_ok=True)
            written.append({"path": str(path), "kind": "directory"})
        else:
            data = contents[spelling]
            if path.exists() and path.read_bytes() != data:
                raise ValueError("shared absolute fixture changed")
            path.write_bytes(data)
            written.append(identity(path))
    return written


def _wait_process(process, timeout):
    """Reap exactly this child without losing its wait4 resource usage."""
    if sys.platform == "win32":
        windows_support = _windows_support()
        code = process.wait(timeout=timeout)
        try:
            memory = windows_support.peak_working_set(process)
            method = ("Win32 GetProcessMemoryInfo PeakWorkingSetSize (bytes); retained waited-child handle; "
                      "single process working-set peak, not a process-tree sum or Python parent RSS")
        except (OSError, RuntimeError, AttributeError) as error:
            memory, method = None, "unavailable: Windows peak working-set query failed: " + str(error)
        return code, memory, method
    if sys.platform not in ("linux", "darwin") or not hasattr(os, "wait4"):
        return (process.wait(timeout=timeout), None,
                "unavailable: wait4 ru_maxrss is not supported by this runner on " + sys.platform)
    deadline = time.monotonic() + timeout
    delay = 0.0005
    while True:
        try:
            pid, status, usage = os.wait4(process.pid, os.WNOHANG)
        except InterruptedError:
            continue
        if pid:
            process.returncode = os.waitstatus_to_exitcode(status)
            scale = 1024 if sys.platform == "linux" else 1
            unit = "KiB converted to bytes" if sys.platform == "linux" else "bytes"
            return (process.returncode, int(usage.ru_maxrss) * scale,
                    "wait4 ru_maxrss (" + unit + "); OS-reported RSS for the waited child; "
                    "not a simultaneous process-tree RSS sum")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(process.args, timeout)
        time.sleep(min(delay, remaining))
        delay = min(delay * 2, 0.01)


def _kill_process(process):
    # Popen.kill() polls on POSIX and could reap the child before wait4 records RSS.
    if os.name == "posix":
        try:
            os.kill(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        process.kill()


def _group_members(group):
    """Observe the original POSIX group; excludes new sessions/process groups."""
    members = []
    if sys.platform == "linux":
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                # comm may contain non-UTF-8 bytes or a truncated UTF-8 name.
                # Only the following ASCII state/numeric fields are interpreted.
                fields = (entry / "stat").read_bytes().rsplit(b")", 1)[1].split()
                if int(fields[2]) == group:
                    members.append({"pid": int(entry.name), "state": fields[0].decode("ascii"),
                                    "start_ticks": int(fields[19]), "session_id": int(fields[3])})
            except (FileNotFoundError, ProcessLookupError):
                continue
    elif sys.platform == "darwin":
        result = subprocess.run(["/bin/ps", "-axo", "pid=,pgid=,stat="],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, check=True, timeout=5)
        for line in result.stdout.splitlines():
            fields = line.split()
            if len(fields) == 3 and int(fields[1]) == group:
                members.append({"pid": int(fields[0]), "state": fields[2].decode("ascii")})
    else:
        raise RuntimeError("process-group completion observation unsupported on " + sys.platform)
    return sorted(members, key=lambda item: item["pid"])


def _running(members):
    return [item for item in members if item["state"][:1] not in ("Z", "X")]


def _leader_exited(process):
    """Observe without reaping: the leader PID remains reserved until wait4.

    CPython before 3.13 hides waitid on macOS (python/cpython#113536).
    Its /bin/ps still observes our unreaped child's zombie state. No PID from
    this observation is used as a new kill target; killpg retains our own PID.
    """
    if hasattr(os, "waitid") and hasattr(os, "WNOWAIT"):
        status = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        return status is not None and status.si_pid == process.pid
    if sys.platform == "darwin":
        result = subprocess.run(["/bin/ps", "-p", str(process.pid), "-o", "stat="],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=5)
        state = result.stdout.strip()
        if result.returncode != 0 or not state:
            raise RuntimeError("owned unreaped leader missing from macOS ps")
        return state[:1] in (b"Z", b"X")
    raise RuntimeError("safe process-group ownership requires an unreaped leader observation")


def _wait_tree(process, timeout, job=None):
    """Stop output writers before hashing their ordinary-file streams.

    POSIX non-reaping observation reserves the leader PID until cleanup,
    preventing group-ID reuse before killpg. Windows assigns a suspended child to a Job
    before resuming it. A surviving descendant consumes the same deadline.
    """
    deadline = time.monotonic() + timeout
    timed_out, leader_exited = False, False
    if os.name == "posix":
        observed, members = {}, []
        while True:
            if not leader_exited:
                leader_exited = _leader_exited(process)
            if leader_exited:
                members = _group_members(process.pid)
                observed.update({item["pid"]: item for item in members if item["pid"] != process.pid})
                if not _running(members):
                    break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            time.sleep(min(0.01, remaining))
        before = _group_members(process.pid) if timed_out else members
        observed.update({item["pid"]: item for item in before if item["pid"] != process.pid})
        if timed_out:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            cleanup_deadline = time.monotonic() + 10
            while True:
                members = _group_members(process.pid)
                if not _running(members):
                    break
                if time.monotonic() >= cleanup_deadline:
                    raise RuntimeError("SIGKILL did not quiesce owned group: " + repr(members))
                time.sleep(0.01)
        tree = {"kind": "posix-session-process-group", "group_id": process.pid,
                "scope": "original process group; new sessions/groups are outside this contract",
                "leader_pid_reserved_until_cleanup": True,
                "leader_exited_before_cleanup": leader_exited,
                "descendants_observed": sorted(observed.values(), key=lambda item: item["pid"]),
                "before_cleanup": before, "after_cleanup": members,
                "termination_requested": timed_out, "complete": not _running(members)}
    elif sys.platform == "win32":
        if job is None or not job.attached or not job.resumed:
            raise RuntimeError("Windows child not contained before resume")
        try:
            process.wait(timeout=max(0, deadline - time.monotonic()))
            leader_exited = True
        except subprocess.TimeoutExpired:
            timed_out = True
        while not timed_out:
            accounting = job.accounting()
            if accounting["active_processes"] == 0:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            time.sleep(min(0.01, remaining))
        before = job.accounting()
        if timed_out:
            job.terminate()
        cleanup_deadline = time.monotonic() + 10
        while True:
            after = job.accounting()
            if after["active_processes"] == 0:
                break
            if time.monotonic() >= cleanup_deadline:
                raise RuntimeError("TerminateJobObject did not quiesce owned job: " + repr(after))
            time.sleep(0.01)
        tree = {"kind": "win32-job", "created_suspended": True, "attached_before_resume": True,
                "breakaway_allowed": False, "kill_on_job_close": True,
                "leader_exited_before_cleanup": leader_exited,
                "before_cleanup": before, "after_cleanup": after,
                "termination_requested": job.terminated, "complete": after["active_processes"] == 0}
    else:
        raise RuntimeError("contained process execution unsupported on " + sys.platform)
    # Set before wait4: an interrupt between the OS reap and returncode assignment
    # must never trigger a later killpg against a potentially recycled group ID.
    process._yavo_reap_started = True
    code, memory, measurement = _wait_process(process, 10)
    return code, memory, measurement, timed_out, tree


def _abort_tree(process, job):
    """Finish ownership cleanup on exceptions, including pre-Job interruption."""
    if os.name == "posix":
        if process.returncode is not None or getattr(process, "_yavo_reap_started", False):
            return  # The tree was already quiesced before its final reap began.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        deadline = time.monotonic() + 10
        while _running(_group_members(process.pid)):
            if time.monotonic() >= deadline:
                raise RuntimeError("interrupted process group did not quiesce")
            time.sleep(0.01)
    else:
        if job is not None and job.attached:
            job.terminate()
            deadline = time.monotonic() + 10
            while job.accounting()["active_processes"]:
                if time.monotonic() >= deadline:
                    raise RuntimeError("interrupted Windows job did not quiesce")
                time.sleep(0.01)
        elif process.returncode is None:
            _kill_process(process)  # CREATE_SUSPENDED but not yet assigned to a Job.
    if process.returncode is None:
        process._yavo_reap_started = True
        _wait_process(process, 10)


def _error_output(stack, directory, stream, kind):
    if kind == "read-only":
        path = directory / (stream + "-read-only.bin")
        path.write_bytes(b"read-only output fixture\n")
        before = identity(path)
        handle = stack.enter_context(path.open("rb"))
        evidence = {"kind": kind, "path": str(path), "fixture_before": before}
        expected = (errno.EBADF, errno.EACCES)
    elif kind == "dev-full" and stream == "stdout" and sys.platform == "linux":
        path = Path("/dev/full")
        device = path.stat()
        if not stat.S_ISCHR(device.st_mode):
            raise RuntimeError("/dev/full is not a character device")
        handle = stack.enter_context(path.open("wb", buffering=0))
        evidence = {"kind": kind, "path": str(path),
                    "device": {"mode": device.st_mode, "rdev": device.st_rdev}}
        expected = (errno.ENOSPC,)
    else:
        raise ValueError("unsupported " + stream + " output error fixture: " + repr(kind))
    try:
        os.write(handle.fileno(), b"x")
    except OSError as error:
        if error.errno not in expected:
            raise RuntimeError("output fixture produced wrong write failure") from error
        evidence["write_precondition"] = {"operation": "os.write", "bytes_attempted": 1,
                                          "success": False, "errno": error.errno,
                                          "winerror": getattr(error, "winerror", None)}
    else:
        raise RuntimeError("output fixture accepted a write")
    evidence["capture_kind"] = "no-stream-capture"
    return handle, evidence


def validate_output_redirections(record, expected, resolve=Path):
    """Offline replay of fixture/capture identities; never open a device."""
    actual = record.get("output_redirections", {})
    if set(actual) != set(expected):
        raise ValueError("output redirection inventory differs")
    for stream, kind in expected.items():
        item = actual[stream]
        if kind == "file":
            if (item.get("kind") != "file" or item.get("capture_kind") != "no-stream-capture"
                    or item.get("created_exclusively") is not True):
                raise ValueError("file redirection contract differs")
            capture, fixture = record[stream], item["fixture"]
            data = resolve(fixture["path"]).read_bytes()
            if (item["path"] != fixture["path"] or len(data) != fixture["bytes"]
                    or sha(data) != fixture["sha256"] or resolve(capture["path"]).read_bytes() != b""
                    or capture["bytes"] != 0 or capture["sha256"] != sha(b"")):
                raise ValueError("file redirection bytes differ")
            continue
        precondition = item.get("write_precondition", {})
        if (item.get("kind") != kind or item.get("capture_kind") != "no-stream-capture"
                or precondition.get("operation") != "os.write"
                or precondition.get("bytes_attempted") != 1 or precondition.get("success") is not False):
            raise ValueError("output redirection precondition differs")
        capture = record[stream]
        data = resolve(capture["path"]).read_bytes()
        if data != b"" or capture["bytes"] != 0 or capture["sha256"] != sha(b""):
            raise ValueError("redirected stream has nonempty capture")
        if kind == "read-only":
            before, after = item["fixture_before"], item["fixture"]
            if before != after or item["path"] != after["path"]:
                raise ValueError("read-only output fixture changed")
            data = resolve(after["path"]).read_bytes()
            if len(data) != after["bytes"] or sha(data) != after["sha256"]:
                raise ValueError("read-only output fixture bytes differ")
            if precondition.get("errno") not in (errno.EBADF, errno.EACCES):
                raise ValueError("read-only write did not fail with access error")
        elif kind == "dev-full":
            if (item.get("path") != "/dev/full" or precondition.get("errno") != errno.ENOSPC
                    or not stat.S_ISCHR(item.get("device", {}).get("mode", 0))):
                raise ValueError("full-device write did not fail with ENOSPC")
        else:
            raise ValueError("unknown output redirection kind")
    return True


def execute(argv, directory, cwd, environment, overrides, timeout, stdin=None, stdin_error=False,
            stdout_error=False, stderr_error=False, stdout_redirect=None):
    """Capture stable ordinary files after the contained command tree stops."""
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    arguments = [value if isinstance(value, bytes) else str(value) for value in argv]
    if os.name != "posix" and any(isinstance(value, bytes) for value in arguments):
        raise ValueError("native byte arguments require POSIX; Windows arguments are UTF-16")
    actual_environment = dict(environment)
    actual_environment.update({str(key): str(value) for key, value in overrides.items()})
    stdout_path, stderr_path = directory / "stdout.bin", directory / "stderr.bin"
    stdin_path, stdin_handle, stdin_fd = None, None, None
    stdin_fixture, stdin_record = None, None
    started = time.monotonic()
    timed_out, exit_code, launch_error = False, None, None
    peak_memory = None
    memory_measurement = "unavailable: command did not start or was not reaped"
    tree, redirections = None, {}
    try:
        if stdin_error == "win32-pipe-write-end":
            stdin_fixture = _windows_support().unreadable_stdin_pipe()
            child_stdin, stdin_record = stdin_fixture.__enter__()
        elif stdin_error:
            if os.name != "posix":
                raise ValueError("directory stdin read-error probe is POSIX-only")
            stdin_path = directory / "stdin-directory"
            stdin_path.mkdir()
            stdin_fd = os.open(stdin_path, os.O_RDONLY)
            child_stdin = stdin_fd
        elif stdin is not None:
            stdin_path = directory / "stdin.bin"
            stdin_path.write_bytes(stdin)
            stdin_handle = stdin_path.open("rb")
            child_stdin = stdin_handle
        else:
            child_stdin = subprocess.DEVNULL
        with ExitStack() as stack:
            stdout_file = stack.enter_context(stdout_path.open("wb"))
            stderr_file = stack.enter_context(stderr_path.open("wb"))
            if stdout_redirect is not None:
                if stdout_error:
                    raise ValueError("stdout redirection and output-error fixture are mutually exclusive")
                destination = Path(stdout_redirect).resolve()
                stdout_file = stack.enter_context(destination.open("xb"))
                redirections["stdout"] = {"kind": "file", "path": str(destination),
                                          "capture_kind": "no-stream-capture", "created_exclusively": True}
            if stdout_error:
                stdout_file, redirections["stdout"] = _error_output(stack, directory, "stdout", stdout_error)
            if stderr_error:
                stderr_file, redirections["stderr"] = _error_output(stack, directory, "stderr", stderr_error)
            job = stack.enter_context(_windows_support().ProcessJob()) if sys.platform == "win32" else None
            options = {"start_new_session": True} if os.name == "posix" else {
                "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | job.CREATE_SUSPENDED}
            process = None
            try:
                process = subprocess.Popen(arguments, cwd=cwd, env=actual_environment,
                                           stdin=child_stdin, stdout=stdout_file, stderr=stderr_file, **options)
                try:
                    if job is not None:
                        job.attach_and_resume(process)
                    exit_code, peak_memory, memory_measurement, timed_out, tree = _wait_tree(process, timeout, job)
                except BaseException:
                    _abort_tree(process, job)
                    raise
            except (OSError, RuntimeError) as error:
                launch_error = str(error)
    finally:
        if stdin_handle is not None:
            stdin_handle.close()
        if stdin_fd is not None:
            os.close(stdin_fd)
        if stdin_fixture is not None:
            stdin_fixture.__exit__(None, None, None)
    elapsed = time.monotonic() - started
    out, err = stdout_path.read_bytes(), stderr_path.read_bytes()
    displayed_arguments = [value.decode("utf-8", "backslashreplace") if isinstance(value, bytes) else value
                           for value in arguments]
    record = {"argv": displayed_arguments, "cwd": str(Path(cwd).resolve()), "environment": dict(overrides),
              "exit_code": exit_code, "timed_out": timed_out, "launch_error": launch_error,
              "timeout_seconds": timeout,
              "elapsed_seconds": elapsed, "peak_process_memory_bytes": peak_memory,
              "memory_measurement": memory_measurement,
              "stdout": identity(stdout_path), "stderr": identity(stderr_path),
              "stdin": (stdin_record if stdin_record is not None else
                        {"path": str(stdin_path), "kind": "directory-read-error"} if stdin_error else
                        identity(stdin_path) if stdin_path is not None else {"kind": "devnull"})}
    if tree is not None:
        record["process_tree"] = tree
    if any(isinstance(value, bytes) for value in arguments):
        record["argv_bytes"] = [os.fsencode(value).hex() for value in arguments]
    if redirections:
        for item in redirections.values():
            if item["kind"] in ("read-only", "file"):
                item["fixture"] = identity(item["path"])
        record["output_redirections"] = redirections
    save(directory / "command.json", record)
    return record, out, err


def run_case(program, case, directory, environment, overrides, timeout=10, absolute_root=None):
    args, contents, stdin, wanted = load_case(case, absolute_root)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    inputs = directory / "inputs"
    files = materialize(case, inputs, contents, absolute_root)
    command, out, err = execute([program, *args], directory / "command", inputs,
                                environment, overrides, timeout, stdin=stdin,
                                stdin_error=case.get("stdin_error", False))
    checks = {"completed": not command["timed_out"] and command["launch_error"] is None,
              "exit": command["exit_code"] == wanted["exit"],
              "stdout": out == expected_stdout(wanted), "stderr": stderr_matches(err, wanted)}
    row = {"id": case["id"], "passed": all(checks.values()), "checks": checks,
           "command": command, "input_files": files, "expected": wanted}
    return row, out, err

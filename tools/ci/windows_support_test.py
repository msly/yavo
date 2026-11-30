"""Native-only controls for UTF-16 environments, inherited pipe errors and child RSS."""
from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import sys
import tempfile

import csv_support as execution
import windows_support


def require(condition, message):
    if not condition:
        raise ValueError(message)


def qualify(output, cases):
    require(sys.platform == "win32", "Windows controls require actual Windows execution")
    work = Path(tempfile.mkdtemp(prefix="native-", dir=output))
    report = {"schema": "yavo-windows-native-controls/1", "status": "running",
              "platform": sys.platform, "work": str(work), "checks": [],
              "sources": [execution.identity(Path(__file__)), execution.identity(Path(windows_support.__file__)),
                          execution.identity(Path(execution.__file__)), execution.identity(Path(sys.executable))],
              "started_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    try:
        for case in cases:
            if case["mode"] != "env":
                continue
            name, value = next(iter(case["environment"].items()))
            raw = bytes.fromhex(value["utf16le_hex"])
            environment = dict(os.environ)
            environment[name] = raw.decode("utf-16-le", errors="surrogatepass")
            try:
                converted = raw.decode("utf-16-le", errors="strict").encode("utf-8").hex()
                error = 0
            except UnicodeDecodeError:
                converted, error = None, windows_support.ERROR_NO_UNICODE_TRANSLATION
            expected = {"utf16le_hex": raw.hex(), "utf8_hex": converted, "error": error}
            command, stdout, stderr = execution.execute(
                [sys.executable, windows_support.__file__, "--environment-probe", name],
                work / case["id"], execution.ROOT, environment, {}, 15)
            passed = (command["exit_code"] == 0 and not command["timed_out"] and
                      command["launch_error"] is None and stderr == b"" and json.loads(stdout) == expected)
            report["checks"].append({"id": case["id"], "passed": passed, "expected": expected,
                                     "command": command})
            require(passed, "CreateProcessW/GetEnvironmentVariableW/strict conversion control failed: " + case["id"])
        command, stdout, stderr = execution.execute(
            [sys.executable, windows_support.__file__, "--stdin-probe"],
            work / "inherited-stdin", execution.ROOT, os.environ, {}, 15,
            stdin_error="win32-pipe-write-end")
        expected = {"success": False, "bytes_read": 0, "error": windows_support.ERROR_ACCESS_DENIED}
        passed = (command["exit_code"] == 0 and not command["timed_out"] and
                  command["launch_error"] is None and stderr == b"" and json.loads(stdout) == expected)
        report["checks"].append({"id": "inherited_write_pipe_read_error", "passed": passed,
                                 "expected": expected, "command": command})
        require(passed, "child did not inherit the required unreadable pipe handle")

        # Keep this allocation alive across both child waits. A parent/tree/cumulative
        # measurement cannot pass the small-child bound, unlike the exact process handle.
        parent = bytearray(128 * 1024 * 1024)
        parent[::4096] = b"x" * (len(parent) // 4096)
        rows = []
        for name, program, expected in [
            ("small", "import sys; sys.stdout.buffer.write(b'small\\n')", b"small\n"),
            ("allocated", "import sys; data=bytearray(64*1024*1024); data[::4096]=b'x'*(len(data)//4096); sys.stdout.buffer.write(b'allocated\\n')", b"allocated\n"),
        ]:
            command, stdout, stderr = execution.execute([sys.executable, "-I", "-c", program],
                work / ("memory-" + name), execution.ROOT, os.environ, {}, 15)
            require(command["exit_code"] == 0 and not command["timed_out"] and
                    command["launch_error"] is None and stdout == expected and stderr == b"",
                    "memory control child failed: " + name)
            rows.append(command)
        small, allocated = [row["peak_process_memory_bytes"] for row in rows]
        passed = (type(small) is int and type(allocated) is int and 0 < small < 64 * 1024 * 1024
                  and allocated >= 64 * 1024 * 1024 and allocated - small >= 48 * 1024 * 1024)
        report["checks"].append({"id": "retained_child_peak_working_set", "passed": passed,
                                 "parent_live_bytes": len(parent), "allocated_child_bytes": 64 * 1024 * 1024,
                                 "small_child_peak_bytes": small, "allocated_child_peak_bytes": allocated,
                                 "commands": rows})
        require(passed, "retained process handle did not report isolated, short-child working-set peaks")
        report["status"] = "passed"
    except Exception as error:
        report.update(status="failed", error=str(error))
    finally:
        report["completed_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        execution.save(work / "receipt.json", report)
    require(report["status"] == "passed", "Windows native controls failed; see " + str(work / "receipt.json") + ": " + report.get("error", ""))
    return {"status": "passed", "checks": len(report["checks"]), "receipt": execution.identity(work / "receipt.json")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=execution.ROOT / "compiler/target/ci/windows-native-controls")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("this command must run on Windows; no emulated success or silent skip")
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((execution.ROOT / "selfhost/tests/errors55/windows-cases.json").read_bytes())
    print(json.dumps(qualify(args.output, manifest["cases"]), ensure_ascii=False))


if __name__ == "__main__":
    main()

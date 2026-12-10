#!/usr/bin/env python3
"""Execution regressions and receipt-tampering controls; no Rust or toolchain needed."""
import copy
import errno
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
import csv_support as support
import execution_retirement as gate
import selfhost_verify
from execution_retirement_receipt import Replay


class ExecutionContract(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="yavo-execution104-")
        self.root = Path(self.temporary.name).resolve()
        self.python = Path(sys.executable).resolve()

    def tearDown(self):
        self.temporary.cleanup()

    def execute(self, name, script, timeout=3, **kwargs):
        return support.execute([self.python, "-c", script], self.root / name, self.root,
                               os.environ, {}, timeout, **kwargs)

    def test_two_streams_exceed_pipe_capacity(self):
        record, out, err = self.execute("large", "import os; os.write(1,b'O'*2097152); os.write(2,b'E'*2097152)")
        self.assertEqual((record["exit_code"], out, err), (0, b"O" * 2097152, b"E" * 2097152))
        gate.check_tree(record)

    def test_original_concurrent_streams_preserve_complete_hashes(self):
        report = {"commands": [], "artifacts": {}, "stability": {}, "environment_overrides": {}}
        live = gate.Live(self.root, report, {}, os.environ)
        probe = live.file("original-process.py", gate.PROCESS_FIXTURE)
        wanted = {"exit": 0, "stdout_repeat": ["X", 1048576], "stderr_repeat": ["Y", 1048576]}
        argv = [self.python, probe, "dual"]
        record, out, err = live.command("dual", argv, wanted, timeout=10)
        self.assertEqual(record["stdout"]["bytes"], 1048576)
        self.assertEqual(record["stderr"]["bytes"], 1048576)
        self.assertEqual(record["stdout"]["sha256"], hashlib.sha256(b"X" * 1048576).hexdigest())
        self.assertEqual(record["stderr"]["sha256"], hashlib.sha256(b"Y" * 1048576).hexdigest())
        Replay(self.root, report).command("dual", argv, wanted, timeout=10)
        # A wrong full-stream hash is rejected even if the preserved bytes are right.
        record["stderr"]["sha256"] = hashlib.sha256(err[:-1]).hexdigest()
        support.save(self.root / "commands/dual/command.json", record)
        with self.assertRaises(ValueError):
            Replay(self.root, report).command("dual", argv, wanted, timeout=10)

    @unittest.skipUnless(os.name == "posix", "original process.rs orphan contract is Unix-only")
    def test_original_parent_exit_child_ready_deadline_is_one_complete_case(self):
        report = {"commands": [], "artifacts": {}, "stability": {}, "environment_overrides": {}}
        live = gate.Live(self.root, report, {}, os.environ)
        probe = live.file("original-process.py", gate.PROCESS_FIXTURE)
        marker = self.root / "child.pid"
        wanted = {"exit": 0, "timed_out": True, "orphan": True, "descendants": 1,
                  "stdout": "child ready\n", "stderr": "", "maximum_elapsed_seconds": 3}
        argv = [self.python, probe, "parent", marker]
        record, out, err = live.command("parent", argv, wanted, timeout=.5)
        child = int(marker.read_text(encoding="ascii"))
        self.assertIn(child, [x["pid"] for x in record["process_tree"]["before_cleanup"]])
        paths = [self.root / "commands/parent" / (name + ".bin") for name in ("stdout", "stderr")]
        live.stable("parent", paths)
        replay = Replay(self.root, report)
        replay.command("parent", argv, wanted, timeout=.5)
        replay.stable("parent", paths)
        changed = copy.deepcopy(record)
        changed["elapsed_seconds"] = 3
        with self.assertRaises(ValueError):
            gate.judge(changed, out, err, wanted)

    def test_product_stderr_and_dual_capture_limits_reject_partial_evidence(self):
        verify = selfhost_verify
        for stdout in (b"", b"X" * verify.CAPTURE_PAYLOAD):
            wanted = {"stdout": stdout, "stderr": b"Y" * verify.CAPTURE_PAYLOAD}
            report = {"schema": "yavo-verify/1", "overall": "failed", "exit_code": 1,
                      "policy": {"timeout_ms": 10000}}
            test = {"status": "failed", "exit_code": 0, "timed_out": False, "signal": None,
                    "success": True, "artifact": "sha256:" + "1" * 64, "artifact_unchanged": True,
                    "capture_limit_bytes": verify.CAPTURE_LIMIT}
            for name, payload in wanted.items():
                truncated = len(payload) > verify.CAPTURE_LIMIT
                test.update({name: payload[:verify.CAPTURE_LIMIT].decode("ascii"),
                             name + "_truncated": truncated, name + "_valid_utf8": True,
                             name + "_bytes": len(payload), name + "_sha256": verify.digest(payload),
                             name + "_matches": None if truncated else True})
            checks = {key: {"status": "passed"} for key in ("front_end", "toolchain", "build")}
            checks["build"]["artifact"] = test["artifact"]
            checks["tests"] = test
            verify.capture_limit_evidence(checks, report, wanted, wanted)
            mutations = [("exit_code", False), ("exit_code", 101), ("timed_out", True),
                         ("signal", 9), ("capture_limit_bytes", verify.CAPTURE_LIMIT + 1)]
            for name, payload in wanted.items():
                mutations.extend([(name + "_bytes", len(payload) + 1), (name + "_sha256", "sha256:" + "0" * 64),
                                  (name + "_truncated", not test[name + "_truncated"]),
                                  (name + "_matches", True if payload else None)])
            for key, value in mutations:
                broken = copy.deepcopy(checks)
                broken["tests"][key] = value
                with self.subTest(mode="both" if stdout else "stderr-only", mutation=key):
                    with self.assertRaises(ValueError):
                        verify.capture_limit_evidence(broken, report, wanted, wanted)
            partial = dict(wanted, stderr=wanted["stderr"][:verify.CAPTURE_LIMIT])
            with self.assertRaises(ValueError):
                verify.capture_limit_evidence(checks, report, partial, wanted)

    def test_deadline_keeps_unsuccessful_exit_and_waited_memory(self):
        record, _, _ = self.execute("timeout", "import time; time.sleep(5)", timeout=.1)
        self.assertTrue(record["timed_out"])
        self.assertNotEqual(record["exit_code"], 0)
        self.assertLess(record["elapsed_seconds"], 3)
        self.assertGreater(record["peak_process_memory_bytes"], 0)
        gate.check_tree(record)
        record, _, _ = self.execute("exit", "raise SystemExit(17)")
        self.assertEqual(record["exit_code"], 17)
        self.assertFalse(record["timed_out"])

    def test_file_input_and_external_output_are_preserved(self):
        destination = self.root / "external.bin"
        record, out, err = self.execute("redirect", "import os,sys; os.write(1,sys.stdin.buffer.read()); os.write(2,b'err')",
                                        stdin=b"file-input\x00\xff", stdout_redirect=destination)
        self.assertEqual((record["exit_code"], out, err), (0, b"", b"err"))
        self.assertEqual(destination.read_bytes(), b"file-input\x00\xff")
        support.validate_output_redirections(record, {"stdout": "file"})
        with self.assertRaises(FileExistsError):
            self.execute("refuse-overwrite", "pass", stdout_redirect=destination)
        self.assertEqual(destination.read_bytes(), b"file-input\x00\xff")

    def test_real_read_only_handles_reject_child_writes(self):
        script = "import os;\ntry: os.write(1,b'x')\nexcept OSError as e: os.write(2,str(e.errno).encode())\n"
        record, out, err = self.execute("readonly", script, stdout_error="read-only")
        self.assertEqual(record["exit_code"], 0)
        self.assertEqual(out, b"")
        self.assertIn(int(err), (errno.EBADF, errno.EACCES))
        support.validate_output_redirections(record, {"stdout": "read-only"})
        item = copy.deepcopy(record)
        item["output_redirections"]["stdout"]["write_precondition"]["success"] = True
        with self.assertRaises(ValueError):
            support.validate_output_redirections(item, {"stdout": "read-only"})
        path = Path(record["output_redirections"]["stdout"]["path"])
        path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            support.validate_output_redirections(record, {"stdout": "read-only"})

    @unittest.skipUnless(sys.platform == "linux", "/dev/full is a Linux-native control")
    def test_full_device_is_write_checked_without_being_read(self):
        script = "import os;\ntry: os.write(1,b'x')\nexcept OSError as e: os.write(2,str(e.errno).encode())\n"
        record, out, err = self.execute("full", script, stdout_error="dev-full")
        self.assertEqual((record["exit_code"], out, int(err)), (0, b"", errno.ENOSPC))
        support.validate_output_redirections(record, {"stdout": "dev-full"})

    @unittest.skipUnless(os.name == "posix", "native byte argv is POSIX-only")
    def test_byte_arguments_are_not_lossily_stringified(self):
        record, out, err = support.execute([self.python, "-c",
            "import os,sys; print(os.fsencode(sys.argv[1]).hex())", b"f\xff"],
            self.root / "argv", self.root, os.environ, {}, 3)
        self.assertEqual((record["exit_code"], out, err), (0, b"66ff\n", b""))
        self.assertEqual(record["argv_bytes"][-1], "66ff")
        self.assertEqual(record["argv"][-1], "f\\xff")
        self.assertEqual(json.loads((self.root / "argv/command.json").read_bytes()), record)

    @unittest.skipUnless(os.name == "posix", "unreaped process-group leader is POSIX-only")
    def test_exited_parent_reserves_group_until_live_descendant_is_killed(self):
        original = os.killpg
        witnessed = []
        def kill(group, sig):
            # A live child PID or unreaped zombie cannot be recycled as an
            # unrelated group's ID between observation and this killpg.
            if hasattr(os, "waitid"):
                status = os.waitid(os.P_PID, group, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                self.assertIsNotNone(status)
                self.assertEqual(status.si_pid, group)
            else:
                import subprocess
                state = subprocess.check_output(["/bin/ps", "-p", str(group), "-o", "stat="])
                self.assertEqual(state.strip()[:1], b"Z")
            witnessed.append((group, sig))
            return original(group, sig)
        with mock.patch.object(os, "killpg", side_effect=kill):
            record, out, _ = support.execute(["/bin/sh", "-c", "sleep 5 & printf '%s\\n' \"$!\"; exit 0"],
                self.root / "orphan", self.root, os.environ, {}, .2)
        self.assertEqual(record["exit_code"], 0)
        self.assertTrue(record["timed_out"])
        self.assertEqual(witnessed, [(record["process_tree"]["group_id"], signal.SIGKILL)])
        child = int(out.strip())
        self.assertIn(child, [x["pid"] for x in record["process_tree"]["before_cleanup"]])
        gate.check_tree(record, orphan=True, descendants=1)
        before = support.identity(self.root / "orphan/stdout.bin")
        time.sleep(.15)
        self.assertEqual(support.identity(self.root / "orphan/stdout.bin"), before)

    def test_success_waits_for_finite_descendant_output(self):
        probe = gate.FIXTURES / "harness_probe.py"
        record, out, err = support.execute([self.python, probe, "finite-parent"],
            self.root / "finite", self.root, os.environ, {}, 5)
        self.assertEqual((record["exit_code"], record["timed_out"]), (0, False))
        self.assertEqual((out, err), (b"parent-exit\nchild-complete\n", b"child-error-stream\n"))
        gate.check_tree(record)

    @unittest.skipUnless(sys.platform == "linux", "Linux proc comm uses native bytes")
    def test_non_utf8_process_name_does_not_break_group_observation(self):
        record, out, err = self.execute("native-name", "import ctypes; assert ctypes.CDLL(None).prctl(15,b'\\xff'*15,0,0,0)==0; print('named')")
        self.assertEqual((record["exit_code"], out, err), (0, b"named\n", b""))
        gate.check_tree(record)

    def test_freeze_rejects_rebased_expectations(self):
        gate.frozen_inputs({})
        with mock.patch.object(gate, "FREEZE_SHA256", "0" * 64):
            with self.assertRaises(ValueError):
                gate.frozen_inputs({})

    @unittest.skipUnless(sys.platform == "win32", "requires real Win32 suspended processes and Jobs")
    def test_job_interruptions_terminate_and_wait_before_capture_closes(self):
        windows = support._windows_support()
        attach = windows.ProcessJob.attach_and_resume
        for resumed in (False, True):
            observed = []
            def interrupt(job, process):
                observed.append((job, process))
                if resumed:
                    attach(job, process)
                raise KeyboardInterrupt("injected after Popen")
            with mock.patch.object(windows.ProcessJob, "attach_and_resume", interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self.execute("interrupted-" + str(resumed), "import time; time.sleep(30)")
            self.assertEqual(len(observed), 1)
            job, process = observed[0]
            self.assertIsNone(job.handle)
            self.assertIsNotNone(process.returncode)
            self.assertNotEqual(process.returncode, 0)

    @unittest.skipUnless(os.name == "posix", "POSIX group ID reuse prevention")
    def test_abort_never_signals_after_final_reap_begins(self):
        child = mock.Mock(pid=123456, returncode=None, _yavo_reap_started=True)
        with mock.patch.object(os, "killpg") as kill:
            support._abort_tree(child, None)
        kill.assert_not_called()

    def test_replay_rejects_rehashed_wrong_output_and_missing_commands(self):
        report = {"commands": [], "artifacts": {}, "stability": {}, "environment_overrides": {}}
        live = gate.Live(self.root, report, {}, os.environ)
        argv = [self.python, "-c", "import os; os.write(1,b'ok\\n')"]
        wanted = {"exit": 0, "stdout": "ok\n", "stderr": "", "semantic": True}
        live.command("case", argv, wanted)
        Replay(self.root, report).command("case", argv, wanted)
        logs = self.root / "commands/case"
        (logs / "stdout.bin").write_bytes(b"ok\nextra\n")
        row = report["commands"][0]
        row["command"]["stdout"] = support.identity(logs / "stdout.bin")
        support.save(logs / "command.json", row["command"])
        with self.assertRaises(ValueError):
            Replay(self.root, report).command("case", argv, wanted)
        (logs / "command.json").unlink()
        with self.assertRaises(FileNotFoundError):
            Replay(self.root, report).command("case", argv, wanted)

    def test_raw_judgement_rejects_wrong_exit_and_sanitizer_disguised_as_panic(self):
        record, out, err = self.execute("clean", "import os; os.write(1,b'ok\\n')")
        wanted = {"exit": 0, "stdout": "ok\n", "stderr": "", "semantic": True}
        gate.judge(record, out, err, wanted)
        changed = copy.deepcopy(record)
        changed["exit_code"] = 17
        with self.assertRaises(ValueError):
            gate.judge(changed, out, err, wanted)
        changed["exit_code"] = 101
        with self.assertRaises(ValueError):
            gate.judge(changed, b"", b"yavo panic [P-OOM] at x:1:1: failure\nAddressSanitizer\n",
                       {"exit": 101, "stdout": "", "panic": "P-OOM", "semantic": True})


if __name__ == "__main__":
    unittest.main()

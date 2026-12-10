#!/usr/bin/env python3
"""Negative controls for replaying original filesystem observations."""
import json
import copy
import os
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import unittest
from unittest.mock import patch

import filesystem_retirement as gate
import filesystem_retirement_receipt as reader


class FilesystemEvidenceTests(unittest.TestCase):
    @staticmethod
    def live_member(row):
        tree = row["process_tree"]
        if gate.sys.platform == "win32":
            tree["after_cleanup"]["active_processes"] = 1
        else:
            tree["after_cleanup"] = [{"pid": tree["group_id"], "state": "S"}]

    def command_fixture(self, root, stdin=b"a\0b\n"):
        directory = root / "evidence"
        tape = gate.Tape(directory, os.environ)
        argv = [sys.executable, "-c", "pass"]
        tape.call("run", argv, stdin=stdin)
        tape.finish()
        return directory, argv

    def mutate_command_tape(self, directory, mutate):
        path = directory / "tape.json"
        rows = json.loads(path.read_bytes())
        row = next(item for item in rows if item["op"] == "command")["result"]
        mutate(row)
        gate.support.save(directory / "commands/run/command.json", row)
        gate.support.save(path, rows)

    def test_tape_rejects_forged_completion_tree_and_complete_stdin_identity(self):
        controls = {
            "boolean-exit": lambda r: r.update(exit_code=False),
            "numeric-timed-out": lambda r: r.update(timed_out=0),
            "launch-error": lambda r: r.update(launch_error="not started"),
            "tree-incomplete": lambda r: r["process_tree"].update(complete=False),
            "live-tree-member": self.live_member,
            "wrong-stdin-path": lambda r: r["stdin"].update(path="wrong/elsewhere.bin"),
            "wrong-stdin-size": lambda r: r["stdin"].update(bytes=999),
            "boolean-stream-size": lambda r: r["stdout"].update(bytes=False),
        }
        for name, mutate in controls.items():
            with self.subTest(control=name), tempfile.TemporaryDirectory() as folder:
                directory, argv = self.command_fixture(Path(folder))
                self.mutate_command_tape(directory, mutate)
                with patch.object(gate.support, "execute", side_effect=AssertionError("replay executed command")):
                    with self.assertRaises(ValueError):
                        gate.Tape(directory, replay=True).call("run", argv, stdin=b"a\0b\n")

    def test_top_level_build_emit_and_reject_use_strict_raw_validation(self):
        for label, code, diagnostic in (("build", 0, None), ("emit", 0, None), ("reject", 1, "E0301")):
            with self.subTest(kind=label), tempfile.TemporaryDirectory() as folder:
                work = Path(folder)
                argv = [sys.executable, "-c", "pass" if diagnostic is None else
                        "import sys; print('{\"diagnostic\":\"E0301\"}'); sys.exit(1)"]
                logs = work / "commands" / label
                record, _, _ = gate.support.execute(argv, logs, gate.ROOT, os.environ, {},
                                                     60 if diagnostic else 300)
                reader.raw_command(work, label, record, argv, {}, code, diagnostic)
                controls = [lambda r: r.update(exit_code=bool(code)),
                            lambda r: r.update(timed_out=0),
                            lambda r: r.update(launch_error="forged"),
                            lambda r: r["process_tree"].update(complete=False), self.live_member,
                            lambda r: r.update(stdin={"path": "elsewhere", "bytes": 999, "sha256": "0" * 64})]
                for mutate in controls:
                    row = copy.deepcopy(record)
                    mutate(row)
                    gate.support.save(logs / "command.json", row)
                    with self.assertRaises(ValueError):
                        reader.raw_command(work, label, row, argv, {}, code, diagnostic)

    def test_current_attempt_requires_byte_identical_receipt_mirror(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            work = output / "attempt-proof"
            work.mkdir()
            report = {"work": str(work)}
            raw = json.dumps(report).encode()
            (work / "receipt.json").write_bytes(raw)
            self.assertEqual(reader.current_attempt(output, report, raw), work)
            (work / "receipt.json").write_bytes(json.dumps(report, indent=2).encode())
            with self.assertRaisesRegex(ValueError, "receipt mirror"):
                reader.current_attempt(output, report, raw)
            (work / "receipt.json").unlink()
            with self.assertRaisesRegex(ValueError, "receipt mirror"):
                reader.current_attempt(output, report, raw)
            outside = {"work": str(work / ".." / "attempt-proof")}
            with self.assertRaisesRegex(ValueError, "attempt directory"):
                reader.current_attempt(output, outside, raw)

    def test_runtime_and_replay_dependencies_are_bound(self):
        _, bound = gate.frozen_inputs()
        for relative in ("tools/ci/core_environment.py", "tools/ci/selfhost_driver.py",
                         "tools/ci/full_fixture_receipt.py", "tools/ci/test_summary.py",
                         "tools/ci/test_summary_receipt.py", "tools/ci/windows_support.py",
                         "selfhost/bootstrap.py", "tools/seed/seed.py"):
            path = gate.ROOT / relative
            self.assertEqual(bound[str(path)], gate.support.digest(path), relative)

    def test_observation_names_use_the_same_portable_spelling_on_windows(self):
        root = PureWindowsPath("C:/proof/attempt")
        self.assertEqual((root / "observations/1.bin").relative_to(root).as_posix(), "observations/1.bin")

    def fixture(self, root):
        directory = root / "evidence"
        tape = gate.Tape(directory)
        file = directory / "data"
        tape.write(file, b"original\0bytes")
        self.assertEqual(tape.read(file), b"original\0bytes")
        tape.finish()
        return directory, file

    def test_replay_reads_snapshots_without_running_or_modifying_live_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            directory, file = self.fixture(Path(folder))
            file.write_bytes(b"later mutation")
            with patch.object(gate.support, "execute", side_effect=AssertionError("replay executed a command")):
                tape = gate.Tape(directory, replay=True)
                tape.write(file, b"original\0bytes")
                self.assertEqual(tape.read(file), b"original\0bytes")
                tape.finish()
            self.assertEqual(file.read_bytes(), b"later mutation")

    def test_raw_observation_corruption_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            directory, file = self.fixture(Path(folder))
            (directory / "observations/1.bin").write_bytes(b"corrupt")
            tape = gate.Tape(directory, replay=True)
            tape.write(file, b"original\0bytes")
            with self.assertRaisesRegex(ValueError, "raw file observation"):
                tape.read(file)

    def test_changed_source_setup_and_unconsumed_events_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            directory, file = self.fixture(Path(folder))
            tape = gate.Tape(directory, replay=True)
            with self.assertRaisesRegex(ValueError, "changed operation"):
                tape.write(file, b"different source")
            with self.assertRaisesRegex(ValueError, "unconsumed"):
                tape.finish()

    def test_observation_path_cannot_escape_tape(self):
        with tempfile.TemporaryDirectory() as folder:
            directory, file = self.fixture(Path(folder))
            path = directory / "tape.json"
            rows = json.loads(path.read_bytes())
            rows[1]["result"]["copy"] = "../../outside"
            gate.support.save(path, rows)
            tape = gate.Tape(directory, replay=True)
            tape.write(file, b"original\0bytes")
            with self.assertRaisesRegex(ValueError, "observation path"):
                tape.read(file)

    def test_formal_reader_rejects_preflight_before_using_compiler(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            gate.support.save(root / "receipt.json", {"schema": gate.SCHEMA, "manifest_sha256": gate.MANIFEST_SHA256,
                              "reference_mode": "frozen-fixtures", "formal": False, "status": "development-passed",
                              "host": gate.driver.host_key(), "platform": gate.sys.platform})
            with patch.object(gate.driver, "bootstrap_drivers", side_effect=AssertionError("unqualified compiler used")):
                with self.assertRaisesRegex(ValueError, "formal replay"):
                    reader.verify(root, None)

    def test_frozen_sources_are_independent_and_exact(self):
        manifest, _ = gate.frozen_inputs()
        self.assertEqual(len(manifest["inputs"]), 9)
        self.assertEqual(sum("expected_diagnostic" in r for r in manifest["inputs"]), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)

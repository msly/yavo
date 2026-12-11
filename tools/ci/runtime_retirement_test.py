#!/usr/bin/env python3
"""Focused negative controls for the migrated runtime acceptance predicates."""
from __future__ import annotations

import base64
import copy
from contextlib import redirect_stdout
import gzip
import io
import json
import os
from pathlib import Path, PureWindowsPath
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import csv_support as support
import runtime_retirement as gate
import runtime_retirement_receipt as reader


class RuntimeRetirementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.freeze, cls.programs = gate.contract()
        cls.by_id = {p["id"]: p for p in cls.programs}

    def record(self, code=0):
        return {"exit_code": code, "timed_out": False, "launch_error": None}

    def test_complete_platform_contract(self):
        for platform, count in (("linux", 82), ("darwin", 78), ("win32", 74)):
            plan = gate.matrix(self.programs, platform, "off")
            self.assertEqual(count, sum(len(p["scenarios"]) for p, _, _ in plan))
            for p, role, _ in plan:
                if p["language"] == "yavo":
                    self.assertIn((p, "stage1", "debug"), plan)
                    self.assertIn((p, "stage1", "release"), plan)
                    self.assertIn((p, "stage2", "debug"), plan)
                    self.assertIn((p, "stage2", "release"), plan)
        plan = gate.matrix(self.programs, "linux", "required")
        self.assertEqual(41, sum(len(p["scenarios"]) for p, _, mode in plan if mode == "asan-ubsan"))

    def test_no_nonlinux_sanitizer_claim(self):
        for platform in ("darwin", "win32"):
            with self.assertRaises(ValueError):
                gate.matrix(self.programs, platform, "required")

    def test_frozen_manifest_does_not_accept_rehashed_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "freeze.json"
            value = copy.deepcopy(self.freeze)
            value["files"]["arena_runtime.c"]["sha256"] = "0" * 64
            path.write_text(json.dumps(value))
            with mock.patch.object(gate, "FIXTURES", Path(directory)), self.assertRaisesRegex(ValueError, "frozen manifest"):
                gate.contract()

    def test_full_input_shape_is_retained(self):
        data, records = gate.records_fixture()
        self.assertEqual(2850, len(records))
        self.assertEqual(1024, data.count(b"\r\n"))
        self.assertIn(("long:" + "x" * 70000 + ":終\n\n").encode(), data)
        self.assertIn("input:2047:中文:abcdefghijklmnopqrstuvwxyz", records)
        self.assertEqual(800, sum(line.startswith("write:") for line in records))

    def prepare_copied_inputs(self, output, text_newline):
        """Stop the real producer at its first backend command, after input preparation."""
        original = Path.write_text

        def host_text(path, data, *args, **kwargs):
            kwargs.setdefault("newline", text_newline)
            return original(path, data, *args, **kwargs)

        args = SimpleNamespace(output=output, selfhost_preflight=[], bootstrap_output=None, sanitizers="off")
        with mock.patch.object(Path, "write_text", host_text), \
                mock.patch.object(gate, "qualified_producers", return_value=([], None, None)), \
                mock.patch.object(support, "locked_zig", return_value=(Path(sys.executable), "fixture", "0" * 64)), \
                mock.patch.object(gate, "execute", side_effect=RuntimeError("stop before backend execution")) as execute, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(gate.produce(args), 1)
        execute.assert_called_once()
        report = json.loads((output / "receipt.json").read_bytes())
        self.assertEqual(report["error"], "stop before backend execution")
        return report, Path(report["work"])

    def test_copied_records_use_canonical_bytes_on_both_text_hosts(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(text_newline=repr(newline)), tempfile.TemporaryDirectory() as directory:
                _, work = self.prepare_copied_inputs(Path(directory).resolve(), newline)
                actual = (work / "inputs/records-expected.json").read_bytes()
                self.assertEqual(len(actual), 178772)
                self.assertEqual(support.sha(actual), "409d26f2ef86c1b07ccb44dd75ce61d3282007a1d374409e2a64fa9707828fa3")
                self.assertEqual((work / "inputs/records.bin").read_bytes(), gate.records_fixture()[0])

    def test_original_crlf_input_still_fails_the_existing_reader(self):
        fixture = Path(__file__).with_name("runtime104_windows_records_crlf.json")
        self.assertEqual(support.digest(fixture), "abc2af622399201c76c407293efd7a478588e279d5302e5c8b1ee151af12c7bb")
        archived = json.loads(fixture.read_bytes())
        compressed = base64.b64decode(archived["payload"], validate=True)
        self.assertEqual(len(compressed), archived["compressed_bytes"])
        self.assertEqual(support.sha(compressed), archived["compressed_sha256"])
        original = gzip.decompress(compressed)
        self.assertEqual(len(original), 178773)
        self.assertEqual(support.sha(original), "577f33bad3da91fd56797a8846d8faa65a4ebce73faaa31fa0079d932861994d")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory).resolve()
            report, work = self.prepare_copied_inputs(output, "\r\n")
            path = work / "inputs/records-expected.json"
            canonical = path.read_bytes()
            self.assertEqual(json.loads(original), json.loads(canonical))
            report.update(status="passed", source_free_after=None)
            for data, rejected in ((canonical, False), (original, True)):
                with self.subTest(original_crlf=rejected):
                    path.write_bytes(data)
                    report["copied_inputs"] = [support.identity(p) for p in sorted(path.parent.iterdir())]
                    support.save(work / "receipt.json", report)
                    support.save(output / "receipt.json", report)
                    with mock.patch.object(gate, "qualified_producers", return_value=([], None, None)), \
                            mock.patch.object(support, "locked_zig", side_effect=RuntimeError("passed copied-input checks")):
                        if rejected:
                            with self.assertRaisesRegex(ValueError, "frozen copied bytes records-expected.json"):
                                reader.verify(output, allow_preflight=True)
                        else:
                            with self.assertRaisesRegex(RuntimeError, "passed copied-input checks"):
                                reader.verify(output, allow_preflight=True)

    def test_lines_match_original_rust_semantics(self):
        self.assertEqual(["a", "", "b\r"], gate.rust_lines(b"a\r\n\nb\r"))
        self.assertEqual(["a\u0085b\u2028c\u2029d"], gate.rust_lines("a\u0085b\u2028c\u2029d\n".encode()))
        self.assertEqual([], gate.rust_lines(b""))

    def test_concurrent_reordering_is_valid(self):
        scenario = self.by_id["concurrent-lines"]["scenarios"][0]
        records = list(reversed(gate.records_fixture()[1]))
        self.assertTrue(gate.output_matches(scenario, Path("probe.yv"), self.record(),
                        ("\n".join(records) + "\n").encode(), b""))

    def test_same_count_lost_and_duplicated_records_fail(self):
        scenario = self.by_id["concurrent-lines"]["scenarios"][0]
        records = gate.records_fixture()[1]
        records[5] = records[6]
        with self.assertRaisesRegex(ValueError, "record multiset"):
            gate.output_matches(scenario, Path("probe.yv"), self.record(), ("\n".join(records) + "\n").encode(), b"")

    def test_unicode_line_separator_cannot_mask_interleaving(self):
        scenario = self.by_id["concurrent-read-all"]["scenarios"][0]
        records = gate.records_fixture()[1]
        out = ("\n".join(records) + "\n").encode().replace(b"\n", "\u0085".encode(), 1)
        with self.assertRaises(ValueError):
            gate.output_matches(scenario, Path("probe.yv"), self.record(), out, b"")

    def test_invalid_utf8_cannot_be_lossily_decoded(self):
        scenario = self.by_id["concurrent-lines"]["scenarios"][0]
        with self.assertRaises(UnicodeError):
            gate.output_matches(scenario, Path("probe.yv"), self.record(), b"\xff\n", b"")

    def test_foreign_id_checks_exact_location_for_every_method(self):
        source = Path("/frozen/foreign.yv")
        expected = b"yavo panic [P-ARENA-ID] at /frozen/foreign.yv:5:13: Id belongs to another Arena\n"
        for method in ("get", "getCopy", "getMut", "remove", "has"):
            scenario = self.by_id["foreign-" + method]["scenarios"][0]
            self.assertTrue(gate.output_matches(scenario, source, self.record(101), b"", expected))
            for altered in (expected.replace(b":5:13:", b":5:14:"), expected.replace(b"/frozen/", b"/other/")):
                with self.assertRaises(ValueError):
                    gate.output_matches(scenario, source, self.record(101), b"", altered)

    def test_windows_source_argument_retains_original_forward_slash_oracle(self):
        for method in ("get", "getCopy", "getMut", "remove", "has"):
            source = PureWindowsPath("D:/a/yavo/inputs/foreign_" + method + ".yv")
            spelling = "D:/a/yavo/inputs/foreign_" + method + ".yv"
            self.assertEqual(gate.source_argument(source), spelling)
            args = gate.emission_arguments("compiler.exe", source, "out.c")
            self.assertEqual(args, ["compiler.exe", "emit-c", spelling, "-o", "out.c"])
            scenario = self.by_id["foreign-" + method]["scenarios"][0]
            expected = scenario["oracle"]["stderr"].replace("{source}", spelling).encode()
            self.assertTrue(gate.output_matches(scenario, source, self.record(101), b"", expected))
            for altered in (expected.replace(b":5:13:", b":5:14:"),
                            expected.replace(b"D:/a/yavo/", b"D:/other/"),
                            expected.replace(spelling.encode(), str(source).encode())):
                with self.assertRaises(ValueError):
                    gate.output_matches(scenario, source, self.record(101), b"", altered)

    def test_archived_windows_failure_is_not_reinterpreted_as_a_pass(self):
        path = Path(__file__).with_name("runtime104_windows_path.json")
        self.assertEqual(support.digest(path), "3bbcc6508d11174a3d63be342106933c65abf1474de26ee4e9adb42e15c23263")
        archived = json.loads(path.read_bytes())
        stderr = bytes.fromhex(archived["stderr_hex"])
        self.assertEqual(len(stderr), archived["stderr_bytes"])
        self.assertEqual(support.sha(stderr), archived["stderr_sha256"])
        self.assertEqual(len(stderr), 153)
        self.assertEqual(archived["exit_code"], 101)
        scenario = self.by_id["foreign-get"]["scenarios"][0]
        with self.assertRaisesRegex(ValueError, "foreign stderr"):
            gate.output_matches(scenario, archived["original_source_argument"], self.record(101), b"", stderr)

    def test_windows_spelling_is_portable_to_a_posix_archive_reader(self):
        source = "D:\\a\\yavo\\inputs\\foreign_get.yv"
        expected = "D:/a/yavo/inputs/foreign_get.yv"
        for saved in (source, Path(source), PureWindowsPath(source)):
            self.assertEqual(gate.source_argument(saved), expected)
            self.assertEqual(gate.emission_arguments("compiler", saved, "out.c")[2], expected)

    def test_direct_write_failure_keeps_original_all_predicates(self):
        scenario = self.by_id["direct-stdout"]["scenarios"][0]
        good = b"yavo panic [P-SYSTEM] at /frozen/input.yv:2:5: output write failed\n"
        gate.output_matches(scenario, Path("unused"), self.record(101), b"", good)
        for bad in (good.replace(b":2:5:", b":3:5:"), good.replace(b"output write failed", b"other failure")):
            with self.assertRaises(ValueError):
                gate.output_matches(scenario, Path("unused"), self.record(101), b"", bad)

    def test_zero_write_requires_panic_and_cannot_accept_success_marker(self):
        scenario = self.by_id["controlled-write"]["scenarios"][1]
        for record, stderr in ((self.record(0), b"[P-SYSTEM]"), (self.record(101), b"other error")):
            with self.assertRaises(ValueError):
                gate.output_matches(scenario, Path("probe.c"), record, b"", stderr)

    def test_io_lock_exact_thread_location_and_flush_order(self):
        scenario = self.by_id["io-lock"]["scenarios"][0]
        good = scenario["oracle"]["stderr"].encode()
        for out, err in ((b"afterbefore", good), (b"beforeafter", good.replace(b":41:9:", b":11:4:"))):
            with self.assertRaises(ValueError):
                gate.output_matches(scenario, Path("probe.c"), self.record(101), out, err)

    def test_capability_control_requires_failure_and_right_diagnostic(self):
        for name, marker in (("address", b"AddressSanitizer: heap-use-after-free"),
                             ("undefined", b"runtime error: signed integer overflow")):
            gate.control_matches(name, self.record(1), b"", marker)
            for record, err in ((self.record(0), marker), (self.record(1), b"ordinary program error")):
                with self.assertRaises(ValueError):
                    gate.control_matches(name, record, b"", err)

    def test_missing_or_running_process_tree_fails_replay(self):
        with self.assertRaises(ValueError):
            reader.tree_completed(self.record(), "linux")
        record = {"process_tree": {"kind": "posix-session-process-group", "complete": True,
                  "termination_requested": False, "leader_exited_before_cleanup": True,
                  "leader_pid_reserved_until_cleanup": True, "group_id": 1,
                  "after_cleanup": [{"pid": 2, "state": "S"}]}}
        with self.assertRaises(ValueError):
            reader.tree_completed(record, "linux")

    def test_native_build_deadline_must_match_the_raw_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            logs = root / "actual"
            argv = [sys.executable, "-c", "pass"]
            deadline = support.backend_build_timeout(sys.platform, 180)
            row, _, _ = support.execute(argv, logs, root, dict(os.environ), {}, deadline)
            reader.command(row, logs, argv, root, {}, 0, sys.platform, set(), timeout=deadline)
            for changed in (120, 600, True):
                altered = copy.deepcopy(row); altered["timeout_seconds"] = changed
                support.save(logs / "command.json", altered)
                with self.subTest(deadline=changed), self.assertRaisesRegex(ValueError, "native backend build deadline"):
                    reader.command(altered, logs, argv, root, {}, 0, sys.platform, set(), timeout=deadline)


if __name__ == "__main__":
    unittest.main()

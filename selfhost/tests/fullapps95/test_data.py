#!/usr/bin/env python3
"""Regression controls for frozen data application builds, input fixtures and exit checks."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "selfhost"))
sys.path.insert(0, str(ROOT / "tools/ci"))
import csv_frozen_application as gate
import csv_support
import dep_support


class FrozenDataControls(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name).resolve()

    def test_original_digests_bind_each_scenario_and_reject_simultaneous_wording_changes(self):
        for slug, support in (("csv-check", csv_support), ("dep-index", dep_support.create_support())):
            cases, _, _ = support.frozen_oracle()
            wanted = gate.stderr_digests(slug, cases)
            case = next(c for c in cases if any(d["code"] == "ECLI_USAGE" for d in c["expected"]["diagnostics"]))
            incorrect = b"ECLI_USAGE: alternate wording\n" + support.USAGE.encode("utf-8")
            self.assertTrue(support.stderr_matches(incorrect, case["expected"]))
            self.assertNotEqual(wanted[case["id"]], hashlib.sha256(incorrect).hexdigest())
            with self.assertRaisesRegex(ValueError, "scenario IDs"):
                gate.stderr_digests(slug, cases[:-1])
        frozen_copy = self.directory / "oracle.json"
        frozen_copy.write_bytes(gate.STDERR_FREEZE.read_bytes() + b" ")
        with patch.object(gate, "STDERR_FREEZE", frozen_copy), self.assertRaisesRegex(ValueError, "historical stderr"):
            gate.stderr_digests("dep-index", [])

    def test_case_input_files_and_directory_inventory_after_run(self):
        cases, _, _ = csv_support.frozen_oracle()
        case = next(c for c in cases if any("/" in f["path"] and not f["path"].startswith(".")
                                            and not f["path"].startswith("@") for f in c["files"]))
        cwd = self.directory / "inputs"
        absolute = self.directory / "absolute"
        blobs = self.directory / "blobs"
        _, files, _, _ = csv_support.load_case(case, absolute)
        recorded = csv_support.materialize(case, cwd, files, absolute)
        snapshot = gate.capture_fixture(csv_support, case, cwd, absolute, blobs)
        self.assertEqual(gate.fixture_snapshot(csv_support, case, cwd, absolute), (recorded, snapshot))
        extra = cwd / "new-output"
        extra.touch()
        with self.assertRaisesRegex(ValueError, "file set"):
            gate.capture_fixture(csv_support, case, cwd, absolute, blobs)
        extra.unlink()
        written = next(Path(x["path"]) for x in recorded if "sha256" in x)
        written.write_bytes(b"overwritten fixture")
        with self.assertRaisesRegex(ValueError, "input bytes"):
            gate.capture_fixture(csv_support, case, cwd, absolute, blobs)

    def test_release_substitution_and_undetected_leak(self):
        with self.assertRaisesRegex(ValueError, "build inventory"):
            gate.verify_builds(csv_support, "csv-check", {"debug": {}, "release-a": {}},
                               "stage2", "zig", self.directory, {}, "")
        binary = self.directory / "release-a"
        second = self.directory / "release-b"
        binary.write_bytes(b"program")
        second.write_bytes(binary.read_bytes())
        with self.assertRaisesRegex(ValueError, "identity"):
            gate.check_product(csv_support, csv_support.identity(binary), second)
        logs = self.directory / "leak-run"
        logs.mkdir()
        row = {"argv": [str(binary)], "cwd": str(self.directory), "environment_overrides": {"YAVO_ALLOC_CHECK": "1"},
               "exit_code": 2, "timed_out": False, "launch_error": None}
        (logs / "command.json").write_text(json.dumps(row), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "command outcome"):
            gate.command(row, logs, [binary], self.directory, {"YAVO_ALLOC_CHECK": "1"}, 102, cleanup=True)


if __name__ == "__main__":
    unittest.main()

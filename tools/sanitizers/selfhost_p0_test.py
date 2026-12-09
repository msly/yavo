#!/usr/bin/env python3
"""Small contract controls for the source-free P0 gate, not a compiler qualification."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import p0_contract_test
import selfhost_p0 as gate


class SourceFreeP0Tests(unittest.TestCase):
    def test_original_panic_location_is_not_relaxed(self):
        expected = {"stdout": "", "stderr": "", "exit_code": 101,
                    "panic": {"category": "P-INDEX", "line": 4, "column": 5}}
        output = b"yavo panic [P-INDEX] at fixture.yv:4:5: out of bounds\n"
        self.assertTrue(gate.matches_output(expected, b"", output, 101))
        for changed in (output.replace(b"4:5", b"4:6"),
                        output.replace(b"P-INDEX", b"P-ASSERT"),
                        output + b"extra\n"):
            self.assertFalse(gate.matches_output(expected, b"", changed, 101))
        self.assertFalse(gate.matches_output(expected, b"extra", output, 101))
        self.assertFalse(gate.matches_output(expected, b"", output, 0))

    def test_original_p0_inventory_is_preserved(self):
        contract = gate.contract.inventory(gate.ROOT)
        self.assertFalse(contract["posix_not_applicable"])
        self.assertEqual(len({row["id"] for row in contract["cases"]}), len(contract["cases"]))
        for name in ("panic_index_write.yv", "panic_slice_bounds.yv", "panic_str_boundary.yv"):
            entry = next(row for row in contract["cases"] if row["entry"].endswith("/" + name))
            self.assertEqual(entry["kind"], "panic")
            self.assertIsNotNone(entry["expected"]["panic"]["column"])

    def test_raw_stream_identity_and_command_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "run.stdout").write_bytes(b"ok\n")
            (root / "run.stderr").write_bytes(b"")
            row = {"argv": ["program"], "cwd": str(root), "stdin": {"kind": "devnull"},
                   "exit_code": 0, "timed_out": False,
                   "stdout": gate.identity(root / "run.stdout"), "stderr": gate.identity(root / "run.stderr")}
            self.assertEqual(gate.raw_streams(row, root, "run", ["program"], root, 0), (b"ok\n", b""))
            for changed in ({**row, "argv": ["other"]}, {**row, "exit_code": 1},
                            {**row, "stdin": {"kind": "file"}}, {**row, "timed_out": True}):
                with self.assertRaises(ValueError):
                    gate.raw_streams(changed, root, "run", ["program"], root, 0)
            (root / "run.stdout").write_bytes(b"tampered\n")
            with self.assertRaisesRegex(ValueError, "stdout identity"):
                gate.raw_streams(row, root, "run", ["program"], root, 0)

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("gcc"), "real GCC control requires Linux GCC")
    def test_real_runner_receipt_replay_and_missing_product(self):
        # Handwritten C controls only: never an actual Yavo compiler qualification.
        with tempfile.TemporaryDirectory(prefix="p0-replay-") as tmp:
            root = Path(tmp).resolve() / "checkout"
            bundle = p0_contract_test.P0ContractTests().fixtures(root)
            tools = root / "tools/sanitizers"
            for name in ("run.py", "p0_contract.py"):
                shutil.copyfile(gate.ROOT / "tools/sanitizers" / name, tools / name)
            output = root / "evidence"
            output.mkdir()
            path = output / "bundle.json"
            gate.save(path, bundle)
            runner = subprocess.run([sys.executable, str(tools / "run.py"), str(path),
                                     "--cc", "gcc", "--jobs", "1", "--p0-root", str(root),
                                     "--out", str(output / "sanitizers-run")],
                                    capture_output=True, timeout=60)
            self.assertEqual(runner.returncode, 0, runner.stdout.decode() + runner.stderr.decode())
            with patch.object(gate, "ROOT", root):
                self.assertEqual(gate.verify_sanitizer(output, bundle)["cases"], 2)
                p = output / "sanitizers-run/report.json"
                original = json.loads(p.read_bytes())
                changed = copy.deepcopy(original)
                changed["results"].pop()
                gate.save(p, changed)
                with self.assertRaisesRegex(ValueError, "complete sanitizer results"):
                    gate.verify_sanitizer(output, bundle)


if __name__ == "__main__":
    unittest.main(verbosity=2)

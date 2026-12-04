#!/usr/bin/env python3
"""Fast source-only controls for the native JSON-prefix gate."""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/ci"))
import selfhost_driverjson as gate


class DriverJsonOracleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bound = {}
        cls.manifest, cls.oracle = gate.load_contract(cls.bound)

    def test_frozen_inventory_and_sources(self):
        self.assertEqual(self.manifest["case_count"], 61)
        self.assertEqual(self.manifest["applicable"], gate.COUNTS)
        self.assertEqual(len({case["id"] for case in self.manifest["cases"]}), 61)
        for source in self.manifest["sources"].values():
            self.assertEqual(self.oracle.frontend.evaluate(source), source["expected"])

    def test_prefix_and_raw_stream_controls(self):
        controls = gate.oracle_controls(self.manifest, self.oracle)
        self.assertEqual(len(controls), 15)
        self.assertTrue(all(control["passed"] for control in controls), controls)
        self.assertEqual(sum(control["expected_acceptance"] for control in controls), 1)

    def test_program_json_line_is_opaque_tail(self):
        case = next(case for case in self.manifest["cases"] if case["id"] == "run_json_debug_stdin")
        source = self.manifest["sources"][case["source"]]
        import json
        prefix = json.dumps(self.oracle.document(source), ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        tail = bytes.fromhex(case["expected"]["stdout_tail_hex"])
        self.assertTrue(tail.startswith(b'{"application":true}\n'))
        self.assertEqual(self.oracle.check_result(source, case, prefix + tail, b"child-stderr\n", 0), [])

    def test_promotion_sources_are_original_bytes(self):
        for suite in ("driver49", "diagnostics50"):
            ids = ["promoted_driver49_build_json"] if suite == "driver49" else [
                "promoted_diagnostics50_build_json", "promoted_diagnostics50_run_json"]
            for case_id in ids:
                case = next(case for case in self.manifest["cases"] if case["id"] == case_id)
                self.assertTrue(case["kind"].startswith("real_"))
                source = self.manifest["sources"][case["source"]]
                for item in source["files"]:
                    path = (self.oracle.frontend.ROOT / item["fixture"]).resolve()
                    self.assertTrue(path.is_relative_to(ROOT / "selfhost/tests" / suite))
                    self.assertEqual(self.oracle.frontend.sha(path.read_bytes()), item["sha256"])


if __name__ == "__main__":
    unittest.main()

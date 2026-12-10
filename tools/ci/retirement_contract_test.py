#!/usr/bin/env python3
"""Reject lost historical tests, unresolved assertions and dangling consumers."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import retirement_contract as contract


class CoverageControls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "tools/ci/rust-retirement-coverage.json"
        self.ledger = json.loads((contract.ROOT / "tools/ci/rust-retirement-coverage.json").read_bytes())
        files = {"tools/ci/rust-retirement-coverage.json", "tools/ci/rust-archive.json"}
        files.update(gate for row in self.ledger["entries"] for gate in row["gates"])
        for file in files:
            target = self.root / file
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(contract.ROOT / file, target)

    def write(self):
        self.path.write_text(json.dumps(self.ledger), encoding="utf-8")

    def test_complete_original_inventory(self):
        report = contract.coverage(self.root)
        self.assertEqual(report["declarations"], 180)
        self.assertEqual(report["unmapped"], 0)

    def test_omitted_declaration_is_not_hidden_by_summary(self):
        self.ledger["entries"].pop()
        self.ledger["summary"]["declarations"] = 179
        self.write()
        with self.assertRaisesRegex(ValueError, "omitted or replaced"):
            contract.coverage(self.root)

    def test_unfinished_assertion_is_not_coverage(self):
        self.ledger["entries"][0]["gaps"] = ["original native assertion not yet implemented"]
        self.write()
        with self.assertRaisesRegex(ValueError, "remains unmapped"):
            contract.coverage(self.root)

    def test_deleted_consumer_fails_closed(self):
        gate = self.ledger["entries"][0]["gates"][0]
        (self.root / gate).unlink()
        with self.assertRaisesRegex(ValueError, "consumer is missing"):
            contract.coverage(self.root)

    def test_historical_source_substitution_is_rejected(self):
        self.ledger["source_files"][0]["sha256"] = "0" * 64
        self.write()
        with self.assertRaisesRegex(ValueError, "source identity changed"):
            contract.coverage(self.root)


if __name__ == "__main__":
    unittest.main()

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
        files.update(str(path.relative_to(contract.ROOT)) for path in (contract.ROOT / contract.INTERNAL_DIRECTORY).iterdir() if path.is_file())
        for file in files:
            target = self.root / file
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(contract.ROOT / file, target)

    def write(self):
        self.path.write_text(json.dumps(self.ledger), encoding="utf-8")

    def test_complete_original_inventory(self):
        report = contract.coverage(self.root)
        self.assertEqual(report["declarations"], 195)
        self.assertEqual(report["integration_declarations"], 180)
        self.assertEqual(report["internal_declarations"], 15)
        self.assertEqual(report["registered_helpers_without_independent_assertions"], 1)
        self.assertEqual(report["unmapped"], 0)

    def test_omitted_declaration_is_not_hidden_by_summary(self):
        self.ledger["entries"].pop()
        self.ledger["summary"]["declarations"] = 194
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

    def test_integration_only_inventory_cannot_hide_internal_tests(self):
        self.ledger["entries"] = [row for row in self.ledger["entries"] if row["original"]["path"].startswith("compiler/tests/")]
        self.ledger["summary"]["declarations"] = 180
        self.ledger["summary"]["internal_declarations"] = 0
        self.write()
        with self.assertRaisesRegex(ValueError, "omitted or replaced"):
            contract.coverage(self.root)

    def test_registered_helper_is_not_an_independent_assertion(self):
        row = next(row for row in self.ledger["entries"] if row["id"] == contract.FIXTURE_DECLARATION)
        row["mapping_status"] = "original-contract-implemented"
        self.write()
        with self.assertRaisesRegex(ValueError, "helper cannot be counted"):
            contract.coverage(self.root)

    def test_internal_platform_attribute_cannot_be_removed(self):
        row = next(row for row in self.ledger["entries"] if row["id"] == "process::timeout_kills_pipe_holding_descendants_after_the_parent_exits")
        row["original"]["attributes"] = ["#[test]"]
        row["original"]["platform_attributes"] = []
        self.write()
        with self.assertRaisesRegex(ValueError, "differs from original bytes"):
            contract.coverage(self.root)

    def test_internal_original_bytes_cannot_be_replaced(self):
        path = self.root / contract.INTERNAL_DIRECTORY / "fix.tests.txt"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "original source bytes changed"):
            contract.coverage(self.root)

    def test_production_source_cannot_return_under_an_oracle_filename(self):
        path = self.root / contract.INTERNAL_DIRECTORY / "fix.rs.txt"
        path.write_bytes(b"retired production source")
        with self.assertRaisesRegex(ValueError, "must not contain retired production implementations"):
            contract.coverage(self.root)

    def test_zero_test_modules_remain_in_the_source_scan(self):
        path = self.root / contract.INTERNAL_DIRECTORY / "manifest.json"
        manifest = json.loads(path.read_bytes())
        zero = next(row for row in manifest["source_scan"] if not row["tests"])
        manifest["source_scan"].remove(zero)
        path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "source manifest identity changed"):
            contract.coverage(self.root)

    def test_original_declaration_cannot_borrow_another_function_body(self):
        path = self.root / contract.INTERNAL_DIRECTORY / "manifest.json"
        manifest = json.loads(path.read_bytes())
        file = next(file for file in manifest["files"] if file["path"] == "compiler/src/closure_free.rs")
        first, second = file["declarations"][:2]
        for key in ("body_start", "body_end", "declaration_start", "declaration_end", "declaration_sha256"):
            first[key] = second[key]
        row = next(row for row in self.ledger["entries"] if row["id"] == first["id"])
        row["original"]["declaration_sha256"] = first["declaration_sha256"]
        path.write_text(json.dumps(manifest), encoding="utf-8")
        self.write()
        with self.assertRaisesRegex(ValueError, "source manifest identity changed"):
            contract.coverage(self.root)

    def test_related_callback_examples_do_not_replay_private_api_assertions(self):
        row = next(row for row in self.ledger["entries"] if row["id"].startswith("closure_free::"))
        row["mapping_status"] = "original-contract-implemented"
        self.write()
        with self.assertRaisesRegex(ValueError, "private API assertions cannot be replaced"):
            contract.coverage(self.root)

    def test_historical_api_cannot_claim_formal_current_execution(self):
        row = next(row for row in self.ledger["entries"] if row["id"].startswith("closure_free::"))
        row["validation"]["formal_full_qualified"] = True
        self.write()
        with self.assertRaisesRegex(ValueError, "cannot claim current Full execution"):
            contract.coverage(self.root)


if __name__ == "__main__":
    unittest.main()

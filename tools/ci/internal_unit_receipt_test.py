#!/usr/bin/env python3
"""Reject role aliasing, incomplete qualification and detached product evidence."""
import copy
import json
import unittest

import internal_unit_receipt as reader


def encoded(value):
    return json.dumps(value, sort_keys=True).encode()


class BindingControls(unittest.TestCase):
    def setUp(self):
        work = "/frozen/work"
        binary, generated = b"same fixed-point binary", b"fixed-point C"
        self.files = {work + "/yavo-selfhost": binary, work + "/stages/stage2/yavo-selfhost": binary,
                      work + "/stages/stage2/yavo-selfhost.c": generated}
        self.bootstrap = {"schema": "yavo-selfhost-bootstrap/1", "status": "passed", "validation_tier": "full-fixtures",
                          "reference_mode": "frozen-fixtures", "self_hosted": True, "achieved": "self-hosted-fixed-point",
                          "failed": 0, "checks_failed": 0, "total": 1, "passed": 1, "cases": [{"id": "fixture"}],
                          "checks": [{"id": name, "passed": True} for name in
                                     ("inputs_unchanged_during_run", "self_compilation_fixed_point", "stage3_binary_reproduces_stage2")],
                          "work": work, "inputs": {"manifest_sha256": "f" * 64, "compiler_bundle": {"parts": []},
                              "zig": {"path": "/toolchain/zig", "sha256": "e" * 64},
                              "subset_compiler": {"path": work + "/yavo-selfhost", "sha256": reader.digest(binary)}},
                          "stages": {"stage2_sha256": reader.digest(binary), "stage2_c": {
                              "bytes": len(generated), "sha256": reader.digest(generated)}}}
        self.raw = encoded(self.bootstrap)
        sha = reader.digest(self.raw)
        self.fixtures = {"schema": "yavo-full-fixtures-verification/1", "status": "passed",
                         "bootstrap_receipt_sha256": sha, "manifest_sha256": "f" * 64, "cases": 1}
        self.fixture_raw = encoded(self.fixtures)
        self.after = {"phase": "after", "validation_tier": "full-fixtures", "reference_mode": "frozen-fixtures",
                      "receipt_sha256": sha, "full_fixtures_verification_sha256": reader.digest(self.fixture_raw),
                      "stage0_source_tree_present": False, "command_lookup": dict.fromkeys(("cargo", "rustc", "rustup", "yavo")),
                      "retired_product_contracts": {name: {"bootstrap_receipt_sha256": sha} for name in reader.RETIREMENT_GATES}}
        _, self.producers = reader.bind_full(self.raw, self.fixture_raw, encoded(self.after), self.files.__getitem__)
        self.cli = {"schema": "yavo-selfhost-verify/1", "status": "passed", "producers": copy.deepcopy(self.producers),
                    "bootstrap": {"receipt_sha256": sha, "reference_mode": "frozen-fixtures",
                                  "bundle": self.bootstrap["inputs"]["compiler_bundle"], "zig": self.bootstrap["inputs"]["zig"],
                                  "full_fixtures": {"cases": 1}, "fixed_c": work + "/stages/stage2/yavo-selfhost.c"}}

    def bind(self):
        reader.bind_cli(self.cli, "verify", self.bootstrap, reader.digest(self.raw), self.producers)

    def test_same_fixed_point_bytes_keep_distinct_producer_roles(self):
        self.bind()
        self.assertNotIn("path", self.bootstrap["stages"]["stage2_c"])
        self.assertEqual(self.producers["stage1"]["sha256"], self.producers["stage2"]["sha256"])
        self.assertNotEqual(self.producers["stage1"]["path"], self.producers["stage2"]["path"])

    def test_equal_binary_hash_cannot_alias_stage_two_to_stage_one(self):
        self.cli["producers"]["stage2"]["path"] = self.cli["producers"]["stage1"]["path"]
        with self.assertRaisesRegex(ValueError, "role or binary identity changed"):
            self.bind()

    def test_candidate_result_is_not_formal_qualification(self):
        self.cli["status"] = "preliminary_passed"
        with self.assertRaisesRegex(ValueError, "producer is incomplete"):
            self.bind()

    def test_other_full_receipt_cannot_supply_the_producer(self):
        self.cli["bootstrap"]["receipt_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "same complete Full"):
            self.bind()

    def test_core_is_not_a_full_qualification(self):
        self.bootstrap["validation_tier"] = "core"
        with self.assertRaisesRegex(ValueError, "complete source-free Full"):
            reader.bind_full(encoded(self.bootstrap), self.fixture_raw, encoded(self.after), self.files.__getitem__)

    def test_missing_retirement_gate_is_not_a_completed_environment(self):
        del self.after["retired_product_contracts"]["semantic-retirement"]
        with self.assertRaisesRegex(ValueError, "all eight retirement gates"):
            reader.bind_full(self.raw, self.fixture_raw, encoded(self.after), self.files.__getitem__)


class ProductFileControls(unittest.TestCase):
    def setUp(self):
        self.path = "/product/report.json"
        self.data = encoded({"report_path": self.path})
        report = {"path": self.path, "bytes": len(self.data), "sha256": reader.digest(self.data)}
        out = {"path": "/product/tests.stdout", "bytes": 10, "sha256": "a" * 64}
        err = {"path": "/product/tests.stderr", "bytes": 20, "sha256": "b" * 64}
        run = {"streams": {"stdout": out, "stderr": err}, "report": report,
               "products": {"tests.stdout": copy.deepcopy(out), "tests.stderr": copy.deepcopy(err), "report.json": copy.deepcopy(report)}}
        self.report = {"capture_limit_controls": {role: {"runs": [copy.deepcopy(run)]} for role in ("stage1", "stage2")}}

    def replay(self):
        reader.capture_product_links(self.report, lambda path: self.data)

    def test_product_stream_and_report_paths_are_bound(self):
        self.replay()

    def test_same_bytes_at_an_unrelated_path_cannot_replace_product_output(self):
        self.report["capture_limit_controls"]["stage1"]["runs"][0]["streams"]["stderr"]["path"] = "/elsewhere/expected.bin"
        with self.assertRaisesRegex(ValueError, "stream was detached"):
            self.replay()

    def test_detached_report_cannot_replace_product_report(self):
        self.report["capture_limit_controls"]["stage1"]["runs"][0]["report"]["path"] = "/elsewhere/report.json"
        with self.assertRaisesRegex(ValueError, "report was detached"):
            self.replay()

    def test_report_must_name_its_actual_persisted_path(self):
        self.data = encoded({"report_path": "/elsewhere/report.json"})
        with self.assertRaisesRegex(ValueError, "different report path"):
            self.replay()


if __name__ == "__main__":
    unittest.main()

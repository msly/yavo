#!/usr/bin/env python3
"""Selection and tamper controls; fixture bytes are never executed."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import internal_unit_receipt
import producer_equivalence as gate


def identity(path):
    raw = path.read_bytes()
    return {"path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


class CoreFixture:
    def __init__(self, root, second=b"same compiler fixture"):
        work = root / "work"
        self.paths = [("stage1", work / "yavo-selfhost"),
                      ("stage2", work / "stages/stage2/yavo-selfhost")]
        for (_, path), data in zip(self.paths, (b"same compiler fixture", second)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.producers = {role: identity(path) for role, path in self.paths}
        self.path = root / "receipt.json"
        self.bootstrap = {"schema": "yavo-selfhost-bootstrap/1", "status": "passed", "validation_tier": "core",
                          "reference_mode": "frozen-fixtures", "self_hosted": True,
                          "achieved": "self-hosted-fixed-point", "failed": 0, "checks_failed": 0,
                          "checks": [{"id": name, "passed": True} for name in
                                     ("inputs_unchanged_during_run", "self_compilation_fixed_point", "stage3_binary_reproduces_stage2")],
                          "work": str(work), "inputs": {"compiler_bundle": {"parts": []},
                              "zig": {"path": "/toolchain/zig", "sha256": "e" * 64},
                              "subset_compiler": copy.deepcopy(self.producers["stage1"])},
                          "stages": {"stage2_sha256": self.producers["stage2"]["sha256"]}}
        self.receipt = {"schema": "yavo-selfhost-verify/2", "status": "running",
                        "producers": copy.deepcopy(self.producers),
                        "bootstrap": {"receipt": str(self.path), "reference_mode": "frozen-fixtures",
                                      "bundle": self.bootstrap["inputs"]["compiler_bundle"],
                                      "zig": self.bootstrap["inputs"]["zig"],
                                      "fixed_c": str(work / "stages/stage2/yavo-selfhost.c")}}
        self.resign_bootstrap()

    def resign_bootstrap(self):
        self.path.write_text(json.dumps(self.bootstrap), encoding="utf-8")
        self.receipt["bootstrap"]["receipt_sha256"] = identity(self.path)["sha256"]

    def select(self):
        return gate.select(self.receipt, self.paths)


class ProducerEquivalenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fixture = CoreFixture(self.root)

    def test_identical_bytes_execute_stage_two_and_keep_both_original_paths(self):
        self.assertEqual(self.fixture.select(), [self.fixture.paths[1]])
        receipt = self.fixture.receipt
        self.assertEqual(set(receipt["bootstrap_producers"]), {"stage1", "stage2"})
        self.assertEqual(set(receipt["producers"]), {"stage2"})
        self.assertEqual(receipt["producer_equivalence"]["stage1"]["executed_as"], "stage2")
        self.assertEqual(gate.validate(receipt), ("stage2",))

    def test_different_bytes_execute_both_producers(self):
        fixture = CoreFixture(self.root / "different", b"different compiler fixture")
        self.assertEqual(fixture.select(), fixture.paths)
        self.assertEqual(fixture.receipt["producer_equivalence"], {})
        self.assertEqual(gate.validate(fixture.receipt), ("stage1", "stage2"))

    def test_fix_receipt_uses_the_same_selection_contract(self):
        self.fixture.receipt["schema"] = "yavo-selfhost-fix/2"
        self.assertEqual(self.fixture.select(), [self.fixture.paths[1]])
        self.assertEqual(gate.validate(self.fixture.receipt), ("stage2",))

    def test_mutating_the_unexecuted_producer_is_rejected(self):
        self.fixture.select()
        self.fixture.paths[0][1].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "producer bytes changed: stage1"):
            gate.validate(self.fixture.receipt)

    def test_mutating_the_executed_producer_is_rejected(self):
        self.fixture.select()
        self.fixture.paths[1][1].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "producer bytes changed: stage2"):
            gate.validate(self.fixture.receipt)

    def test_equal_contents_at_another_path_cannot_replace_a_producer(self):
        self.fixture.select()
        self.fixture.receipt["bootstrap_producers"]["stage1"] = copy.deepcopy(self.fixture.producers["stage2"])
        with self.assertRaisesRegex(ValueError, "original producer path changed"):
            gate.validate(self.fixture.receipt)

    def test_execution_tuple_cannot_substitute_an_unbound_path(self):
        other = self.root / "unbound-compiler"
        other.write_bytes(self.fixture.paths[1][1].read_bytes())
        paths = [self.fixture.paths[0], ("stage2", other)]
        with self.assertRaisesRegex(ValueError, "execution path differs"):
            gate.select(self.fixture.receipt, paths)

    def test_changed_equivalence_mapping_is_rejected(self):
        self.fixture.select()
        self.fixture.receipt["producer_equivalence"]["stage1"]["executed_as"] = "stage1"
        with self.assertRaisesRegex(ValueError, "invalid equivalence claim"):
            gate.validate(self.fixture.receipt)

    def test_omitted_nonidentical_producer_is_rejected(self):
        fixture = CoreFixture(self.root / "different", b"different compiler fixture")
        fixture.select()
        del fixture.receipt["producers"]["stage1"]
        with self.assertRaisesRegex(ValueError, "executed producer inventory"):
            gate.validate(fixture.receipt)

    def test_wrong_byte_length_is_rejected(self):
        self.fixture.select()
        self.fixture.receipt["bootstrap_producers"]["stage1"]["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "producer bytes changed"):
            gate.validate(self.fixture.receipt)

    def test_changed_bootstrap_is_rejected(self):
        self.fixture.select()
        self.fixture.path.write_bytes(b"changed receipt")
        with self.assertRaisesRegex(ValueError, "bootstrap receipt changed"):
            gate.validate(self.fixture.receipt)

    def test_full_bootstrap_cannot_opt_in(self):
        self.fixture.bootstrap["validation_tier"] = "full-fixtures"
        self.fixture.resign_bootstrap()
        with self.assertRaisesRegex(ValueError, "requires a successful frozen Core"):
            self.fixture.select()

    def test_failed_fixed_point_cannot_opt_in(self):
        self.fixture.bootstrap["checks"][1]["passed"] = False
        self.fixture.resign_bootstrap()
        with self.assertRaisesRegex(ValueError, "lacks fixed-point"):
            self.fixture.select()

    def test_compact_receipt_cannot_satisfy_full_internal_reader(self):
        self.fixture.select()
        self.fixture.receipt["status"] = "passed"
        with self.assertRaisesRegex(ValueError, "producer is incomplete"):
            internal_unit_receipt.bind_cli(self.fixture.receipt, "verify", self.fixture.bootstrap,
                                          self.fixture.receipt["bootstrap"]["receipt_sha256"], self.fixture.producers)

    def test_archive_callback_rechecks_both_original_binaries(self):
        self.fixture.select()
        paths = [self.fixture.path, *(path for _, path in self.fixture.paths)]
        files = {str(path): path.read_bytes() for path in paths}
        self.assertEqual(gate.validate(self.fixture.receipt, files.__getitem__), ("stage2",))
        files[str(self.fixture.paths[0][1])] = b"tampered archived binary"
        with self.assertRaisesRegex(ValueError, "producer bytes changed: stage1"):
            gate.validate(self.fixture.receipt, files.__getitem__)

    def test_candidate_cli_cannot_opt_in(self):
        for script in ("selfhost_verify.py", "selfhost_fix.py"):
            with self.subTest(script=script):
                result = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name(script)),
                                         "--candidate", "unused", "--coalesce-identical-producers"],
                                        capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 2)
                self.assertIn(b"requires --bootstrap-output", result.stderr)


if __name__ == "__main__":
    unittest.main()

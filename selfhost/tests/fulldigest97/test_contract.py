"""Controls for source-free SHA-256 qualification; no compiler builds."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/ci"))
import selfhost_digest as digest
import core_environment as core
import validation_plan


class DigestContractTests(unittest.TestCase):
    def test_independent_frozen_oracle(self):
        output, report = digest.frozen_vectors({})
        self.assertEqual(report["cases"], 46)
        self.assertEqual(len(output.splitlines()), 46)
        self.assertEqual(digest.VECTOR_EXECUTIONS, 184)
        self.assertEqual(digest.LIVE_VECTOR_EXECUTIONS, 276)

    def test_modified_vectors_even_with_rehashed_manifest_fail(self):
        oracle = digest.vector_oracle()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            here = root / "selfhost/tests/digest50"
            here.mkdir(parents=True)
            for name in ("freeze.json", "vectors.json"):
                shutil.copyfile(digest.VECTORS / name, here / name)
            shutil.copyfile(ROOT / "selfhost/tests/digest50_test.yv", here.parent / "digest50_test.yv")
            with patch.object(oracle, "ROOT", root), patch.object(oracle, "HERE", here):
                self.assertEqual(len(oracle.frozen_expected()[0]), 46)
                p = here / "vectors.json"
                p.write_bytes(p.read_bytes() + b"\n")
                with self.assertRaisesRegex(ValueError, "frozen input changed"):
                    oracle.frozen_expected()
                f = here / "freeze.json"
                data = json.loads(f.read_bytes())
                data["inputs"]["selfhost/tests/digest50/vectors.json"] = {
                    "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                f.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "historical digest freeze changed"):
                    oracle.frozen_expected()

    def test_source_free_gate_rejects_core_and_live_bootstrap(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(core, "inspect", return_value={}):
            path = Path(tmp) / "receipt.json"
            for changes in ({"validation_tier": "core", "reference_mode": "frozen-fixtures"},
                            {"validation_tier": "full", "reference_mode": "live-stage0"},
                            {"validation_tier": "full-fixtures", "reference_mode": "frozen-fixtures",
                             "inputs": {"stage0": {}}}):
                digest.producer.save(path, changes)
                with self.assertRaisesRegex(ValueError, "complete source-free"):
                    digest.complete_producer(path, {}, frozen=True)

    def test_live_contract_still_requires_live_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            digest.producer.save(path, {"validation_tier": "full-fixtures",
                                       "reference_mode": "frozen-fixtures", "inputs": {}})
            with self.assertRaisesRegex(ValueError, "live Rust"):
                digest.complete_producer(path, {})

    def test_environment_attestation_requires_four_distinct_products_and_bound_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp).resolve()
            path = output / "receipt.json"
            raw = output / "underlying.json"
            raw.write_bytes(b"underlying evidence")
            env = {"stage0_source_tree_present": False, "command_lookup": {"rustc": None}}
            report = {"schema": "yavo-selfhost-digest/1", "status": "passed", "formal": True,
                      "reference_mode": "frozen-fixtures", "bootstrap": {"receipt_sha256": "upstream"},
                      "compilers": [{"role": x} for x in ("stage1", "stage2")],
                      "cases": 46, "executions": 184, "passed": 184, "failed": 0,
                      "runs": [{"frontend": stage, "mode": mode, "passed": 46, "alloc_check": True}
                               for stage in ("stage1", "stage2") for mode in ("debug", "release")],
                      "checks": [{"id": x, "passed": True} for x in (
                          "complete_bootstrap_producer", "frozen_vector_inventory",
                          "two_frontend_four_product_vectors", "inputs_unchanged_during_run")],
                      "changed_inputs": [], "source_free_before": env, "source_free_after": env,
                      "underlying": {"receipt": {"path": str(raw), "sha256": digest.producer.digest(raw)}}}
            digest.producer.save(path, report)
            self.assertEqual(core.check_digest(output, "upstream")["digest_vector_executions"], 184)
            for changes in ({"reference_mode": "live-stage0"}, {"executions": 276},
                            {"runs": report["runs"][:3]}, {"runs": report["runs"][:3] + report["runs"][:1]},
                            {"source_free_after": {"stage0_source_tree_present": True, "command_lookup": {}}},
                            {"changed_inputs": ["some input"]}):
                digest.producer.save(path, {**report, **changes})
                with self.assertRaises(ValueError):
                    core.check_digest(output, "upstream")
            digest.producer.save(path, report)
            with self.assertRaises(ValueError):
                core.check_digest(output, "different bootstrap")
            raw.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "receipt changed"):
                core.check_digest(output, "upstream")

    def test_selector_covers_digest_inputs(self):
        import subprocess
        paths = subprocess.check_output(["git", "ls-files", "-z", "--", *validation_plan.FIXTURE_GATE], cwd=ROOT)
        selected = set(paths.decode("utf-8").split("\0"))
        required = {"selfhost/digest.yv", "selfhost/tests/digest50_test.yv", "selfhost/tests/digest50/verify.py",
                    "selfhost/tests/digest50/freeze.json", "selfhost/tests/digest50/vectors.json",
                    "tools/ci/selfhost_digest.py", "tools/ci/core_environment.py",
                    "compiler/runtime/yavo_rt.h", "compiler/toolchain.lock"}
        self.assertFalse(required - selected)


if __name__ == "__main__":
    unittest.main()

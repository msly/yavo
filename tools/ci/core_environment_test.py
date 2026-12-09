#!/usr/bin/env python3
"""Negative controls for Core isolation and its source-free target contracts."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import core_environment as core
import target_reference_inputs as targets


class CoreEnvironmentTests(unittest.TestCase):
    def test_real_tool_lookup_and_scrub(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rust = root / "toolchain"
            rust.mkdir()
            for name in core.seed.RUST_TOOLS:
                exe = rust / (name + (".exe" if os.name == "nt" else ""))
                exe.write_bytes(b"")
                exe.chmod(0o755)
            base = {"PATH": os.pathsep.join([str(rust), str(root)]), "RUSTC": str(exe)}
            with self.assertRaisesRegex(ValueError, "Core PATH"):
                core.inspect(root, base)
            clean, _ = core.seed.rust_free_environment(base)
            self.assertTrue(all(p is None for p in core.inspect(root, clean)["command_lookup"].values()))

    def test_native_matrix_excludes_reference_source_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {"PATH": str(root)}
            self.assertFalse(core.inspect(root, env, require_source_free=True)["stage0_source_tree_present"])
            (root / "compiler/src").mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "source tree"):
                core.inspect(root, env, require_source_free=True)

    def test_source_free_target_contracts_detect_changed_inputs_and_manifests(self):
        for name in ("buildtarget84", "runtarget85"):
            with self.subTest(suite=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                relative = Path("selfhost/tests") / name
                freeze_path = relative / "freeze.json"
                freeze = json.loads((core.ROOT / freeze_path).read_bytes())
                for item in [freeze_path.as_posix(), *freeze["sha256"]]:
                    if item.startswith("compiler/src/"):
                        continue
                    (root / item).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(core.ROOT / item, root / item)

                with patch.object(targets, "ROOT", root):
                    suite = root / relative
                    self.assertEqual(targets.load_freeze(suite, {}), freeze)
                    fixture = suite / "cases.json"
                    modified = fixture.read_bytes() + b"\n"
                    fixture.write_bytes(modified)
                    with self.assertRaisesRegex(ValueError, "frozen input"):
                        targets.load_freeze(suite, {})

                    key = fixture.relative_to(root).as_posix()
                    freeze["sha256"][key] = hashlib.sha256(modified).hexdigest()
                    (root / freeze_path).write_bytes(json.dumps(freeze).encode("utf-8"))
                    with self.assertRaisesRegex(ValueError, "changed historical freeze"):
                        targets.load_freeze(suite, {})

    def test_relative_tool_directory_is_not_a_stable_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for entry in ("", ".", "relative/bin"):
                with self.assertRaisesRegex(ValueError, "relative"):
                    core.inspect(root, {"PATH": os.pathsep.join([str(root), entry])})

    def test_default_stage0_paths_even_off_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("debug/yavo", "release/yavo.exe", "host/release/yavo"):
                path = root / "compiler/target" / name
                path.parent.mkdir(parents=True)
                path.touch()
                with self.assertRaisesRegex(ValueError, "stage0 binary"):
                    core.inspect(root, {"PATH": str(root)})
                path.unlink()

    def test_application_proof_binds_both_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            app = {"schema": "yavo-frozen-applications/1", "status": "passed",
                   "reference_mode": "frozen-fixtures", "bootstrap_receipt_sha256": "bootstrap"}
            path = output / "receipt.json"
            path.write_text(json.dumps(app), encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                core.check_applications(output, "bootstrap")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            proof = {"schema": "yavo-frozen-applications-verification/1", "status": "passed",
                     "bootstrap_receipt_sha256": "bootstrap", "application_receipt_sha256": digest}
            witness = output / "full-applications-verification.json"
            witness.write_text(json.dumps(proof), encoding="utf-8")
            self.assertEqual(core.check_applications(output, "bootstrap")["application_receipt_sha256"], digest)
            for changes in ({"status": "running"}, {"application_receipt_sha256": "other"},
                            {"bootstrap_receipt_sha256": "other"}):
                witness.write_text(json.dumps({**proof, **changes}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "does not match"):
                    core.check_applications(output, "bootstrap")

    def test_data_cli_proof_binds_formal_receipt_and_archive(self):
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            archive = output / "csv-check.tar.gz"
            archive.write_bytes(b"archive identity")
            h = lambda raw: hashlib.sha256(raw).hexdigest()
            metadata = archive.with_suffix(archive.suffix + ".json")
            witness = archive.with_suffix(archive.suffix + ".verification.json")
            receipt = output / "receipt.json"
            count = 137 if os.name == "nt" else 138
            sanitized = 2 * count if sys.platform == "linux" else 0
            env = {"stage0_source_tree_present": False, "command_lookup": {"cargo": None}}
            row = {"schema": "yavo-csv-check-acceptance/1", "status": "passed", "formal": True,
                   "reference_mode": "frozen-fixtures", "producer": "stage2", "bootstrap_receipt_sha256": "bootstrap",
                   "producers": {"stage1": {}, "stage2": {}}, "applicable_scenarios": count,
                   "application_executions": 3 * count, "passed": 3 * count, "failed": 0,
                   "timing_build_attempts": 6, "sanitizer_application_executions": sanitized,
                   "sanitizers": {"status": "passed" if sanitized else "not_applicable"},
                   "source_free_before": env, "source_free_after": env}
            metadata.write_text(json.dumps({"member_prefix": "csv-check", "sha256": h(archive.read_bytes())}), encoding="utf-8")
            def publish(report, changes=None):
                receipt.write_text(json.dumps(report), encoding="utf-8")
                proof = {"schema": "yavo-independent-data-cli-verification/1", "status": "passed",
                         "application": "csv-check", "producer": "stage2", "bootstrap_receipt_sha256": "bootstrap",
                         "application_receipt_sha256": h(receipt.read_bytes()), "native_executions": 3 * count,
                         "sanitizer_executions": sanitized, "cache_builds": 6,
                         "package": {"metadata_sha256": h(metadata.read_bytes()), "sha256": h(archive.read_bytes())}}
                witness.write_text(json.dumps({**proof, **(changes or {})}), encoding="utf-8")
            publish(row)
            self.assertEqual(core.check_data_cli("csv-check", output, archive, "bootstrap")["native_executions"], 3 * count)
            for changes in ({"formal": False}, {"status": "preliminary_passed"}, {"application_executions": 0},
                            {"source_free_after": {**env, "stage0_source_tree_present": True}}):
                publish({**row, **changes})
                with self.assertRaises(ValueError):
                    core.check_data_cli("csv-check", output, archive, "bootstrap")
            for changes in ({"application": "dep-index"}, {"bootstrap_receipt_sha256": "old"}):
                publish(row, changes)
                with self.assertRaises(ValueError):
                    core.check_data_cli("csv-check", output, archive, "bootstrap")
            publish(row)
            archive.write_bytes(b"changed archive")
            with self.assertRaises(ValueError):
                core.check_data_cli("csv-check", output, archive, "bootstrap")

    def test_live_receipt_cannot_attest_frozen_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            receipt = {"status": "passed", "validation_tier": "core",
                       "reference_mode": "frozen-fixtures", "inputs": {},
                       "passed": 2, "total": 2, "checks_passed": 1, "cases": [{"id": "a"}, {"id": "b"}]}
            path.write_text(json.dumps(receipt), encoding="utf-8")
            core.check_receipt(path)
            with self.assertRaises(ValueError):
                core.check_receipt(path, "full-fixtures")
            frozen = {**receipt, "validation_tier": "full-fixtures", "inputs": {"manifest_sha256": "fixture hash"}}
            path.write_text(json.dumps(frozen), encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                core.check_receipt(path, "full-fixtures")
            proof = {"schema": "yavo-full-fixtures-verification/1", "status": "passed", "cases": 2,
                     "manifest_sha256": "fixture hash", "bootstrap_receipt_sha256": "other receipt"}
            verification = path.parent / "full-fixtures-verification.json"
            verification.write_text(json.dumps(proof), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "does not match"):
                core.check_receipt(path, "full-fixtures")
            proof["bootstrap_receipt_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            verification.write_text(json.dumps(proof), encoding="utf-8")
            self.assertEqual(core.check_receipt(path, "full-fixtures")["validation_tier"], "full-fixtures")
            with self.assertRaises(ValueError):
                core.check_receipt(path)
            for changes in ({"inputs": {"stage0": {}}}, {"reference_mode": "live-stage0"}, {"status": "failed"}):
                path.write_text(json.dumps({**receipt, **changes}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    core.check_receipt(path)


if __name__ == "__main__":
    unittest.main()

"""Fail closed on stale qualification, tampered raw outputs and package members."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/ci"))
import core_environment
import selfhost_driver
import test_summary as app
import test_summary_receipt as verify
import validation_plan


class IndependentSummaryTests(unittest.TestCase):
    def test_frozen_producer_requires_complete_source_free_bootstrap(self):
        with patch.object(core_environment, "inspect", return_value={"source_free": True}):
            for upstream in ({"reference_mode": "live-stage0", "full_fixtures": {}},
                             {"reference_mode": "frozen-fixtures"}):
                with self.subTest(upstream=upstream), patch.object(
                        selfhost_driver, "bootstrap_drivers", return_value=([("stage1", Path("compiler"))], upstream)):
                    with self.assertRaisesRegex(ValueError, "complete source-free"):
                        app.frozen_producer(Path("receipt.json"), {})
            with patch.object(selfhost_driver, "bootstrap_drivers", return_value=(
                    [("stage1", Path("compiler"))], {"reference_mode": "frozen-fixtures", "full_fixtures": {}})):
                self.assertEqual(app.frozen_producer(Path("receipt.json"), {})[0], Path("compiler"))
        with patch.object(core_environment, "inspect", side_effect=ValueError("source tree")):
            with self.assertRaisesRegex(ValueError, "source tree"):
                app.frozen_producer(Path("receipt.json"), {})

    def test_oracle_and_all_bound_inputs_trigger_application_gate(self):
        cases, _, _ = app.frozen_oracle()
        self.assertEqual(len(cases), 72)
        self.assertEqual(set(app.historical_stderr(cases)), {case["id"] for case in cases})
        selected = subprocess.check_output(
            ["git", "ls-files", "-z", "--", *validation_plan.APPLICATION_GATE], cwd=ROOT)
        bound = {Path(name).relative_to(ROOT).as_posix() for name in app.gate_inputs()}
        self.assertFalse(bound - set(selected.decode("utf-8").split("\0")))

    def test_raw_commands_require_actual_bytes_invocation_and_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            argv = [sys.executable, "-c", "print('hello')"]
            row, _, _ = app.execute(argv, root / "command", root, dict(os.environ), {}, 10)
            self.assertEqual(verify.raw_command(root / "command", row, argv, root, {}, 0)[0].strip(), b"hello")
            for changes in ({"argv": ["other"]}, {"exit_code": 1}, {"timed_out": True}):
                modified = {**row, **changes}
                app.save(root / "command/command.json", modified)
                with self.assertRaises(ValueError):
                    verify.raw_command(root / "command", modified, argv, root, {}, 0)
            app.save(root / "command/command.json", row)
            (root / "command/stdout.bin").write_bytes(b"corrupted")
            with self.assertRaisesRegex(ValueError, "stdout"):
                verify.raw_command(root / "command", row, argv, root, {}, 0)

    def test_inventory_rejects_missing_and_duplicate_scenarios(self):
        rows = [{"build": "debug", "id": "a"}, {"build": "release", "id": "a"}]
        expected = [("debug", "a"), ("release", "a")]
        verify.inventory(rows, ("build", "id"), expected, "scenario")
        for bad in (rows[:1], rows + rows[:1], [rows[0], rows[0]]):
            with self.assertRaisesRegex(ValueError, "inventory"):
                verify.inventory(bad, ("build", "id"), expected, "scenario")

    def test_fixture_mutation_detected_after_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            place = Path(tmp).resolve() / "case"
            case = {"files": [{"path": "input", "text": "hello"}]}
            contents = {"input": b"hello"}
            initial = app.materialize(case, place, contents)
            self.assertEqual(initial, app.input_snapshot(case, place, contents))
            (place / "input").write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "fixture bytes changed"):
                app.input_snapshot(case, place, contents)

    def test_portable_archive_rechecks_adversarial_names_and_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            output, archive = root / "test-summary", root / "test-summary.tar.gz"
            output.mkdir()
            (output / "empty-caches").mkdir()
            (output / "empty-caches/cache").write_bytes(b"excluded")
            name = "line\r\nbreak" if os.name != "nt" else "ordinary"
            source = output / name
            source.write_bytes(b"original")
            (output / "empty").mkdir()
            subprocess.run([sys.executable, str(ROOT / "tools/ci/package_test_summary.py"),
                            "--input", str(output), "--output", str(archive)], check=True, capture_output=True)
            result = verify.verify_package(output, archive)
            self.assertEqual((result["files"], result["directories"]), (1, 1))
            source.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "tar payload differs"):
                verify.verify_package(output, archive)
            source.write_bytes(b"original")
            (output / "extra").write_bytes(b"unarchived")
            with self.assertRaisesRegex(ValueError, "inventory"):
                verify.verify_package(output, archive)

    def test_environment_proof_cannot_be_reused_with_different_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "test-summary.tar.gz"
            archive.write_bytes(b"archive")
            receipt = root / "receipt.json"
            app.save(receipt, {"schema": "yavo-test-summary-acceptance/1", "status": "passed",
                               "reference_mode": "frozen-fixtures", "producer": "stage1",
                               "bootstrap_receipt_sha256": "upstream"})
            metadata = archive.with_suffix(archive.suffix + ".json")
            app.save(metadata, {"sha256": app.digest(archive)})
            proof = archive.with_suffix(archive.suffix + ".verification.json")
            app.save(proof, {"schema": "yavo-test-summary-verification/1", "status": "passed",
                            "producer": "stage1", "bootstrap_receipt_sha256": "upstream",
                            "application_receipt_sha256": app.digest(receipt),
                            "package": {"sha256": app.digest(archive), "metadata_sha256": app.digest(metadata)}})
            self.assertEqual(core_environment.check_test_summary(root, archive, "upstream")[
                "test_summary_archive_sha256"], app.digest(archive))
            with self.assertRaises(ValueError):
                core_environment.check_test_summary(root, archive, "different")
            archive.write_bytes(b"other")
            with self.assertRaises(ValueError):
                core_environment.check_test_summary(root, archive, "upstream")


if __name__ == "__main__":
    unittest.main()

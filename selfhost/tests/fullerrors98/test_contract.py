"""Source-free standard-error qualification controls without compiler builds."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/ci"))
import selfhost_errors as gate
import selfhost_errors_receipt as receipt
import core_environment as core
import validation_plan


class ErrorsContractTests(unittest.TestCase):
    def test_frozen_inventory_and_both_sanitizer_roles(self):
        cases, oracle, report = gate.load_frozen({})
        self.assertEqual(len(cases), 46 if sys.platform == "win32" else 48)
        self.assertEqual(len(gate.oracle_controls(oracle, cases)), 6)
        self.assertEqual(len(gate.load_windows_counterparts({})[0]), 4)
        self.assertEqual(gate.sanitizer_roles("frozen-fixtures"), ("stage1", "stage2"))
        self.assertEqual(gate.sanitizer_roles("live-stage0"), ("stage0", "stage2"))
        with self.assertRaises(ValueError):
            gate.sanitizer_roles("explicit-reference")

    def test_no_silent_linux_sanitizer_downgrade(self):
        if sys.platform != "linux":
            self.skipTest("Linux-only sanitizer policy")
        with patch.object(sys, "argv", ["selfhost_errors.py", "--sanitizers", "off"]):
            with self.assertRaises(SystemExit) as failure:
                gate.main()
            self.assertEqual(failure.exception.code, 2)

    def test_preliminary_scope_does_not_accept_partial_producers(self):
        for args in (["--selfhost-preflight", "one"],
                     ["--selfhost-preflight", "same", "--selfhost-preflight", "same"],
                     ["--selfhost-preflight", "one", "--selfhost-preflight", "two", "--stage0", "ref"]):
            with patch.object(sys, "argv", ["selfhost_errors.py", *args]):
                with self.assertRaises(SystemExit) as failure:
                    gate.main()
                self.assertEqual(failure.exception.code, 2)

    def test_raw_command_rejects_altered_fixture_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            command = root / "command"
            command.mkdir()
            argv = [sys.executable, "-c", "pass"]
            (command / "stdin.bin").write_bytes(b"input")
            (command / "stdout.bin").write_bytes(b"output")
            (command / "stderr.bin").write_bytes(b"")
            row = {"argv": argv, "cwd": str(root), "environment": {}, "exit_code": 0,
                   "timed_out": False, "launch_error": None,
                   "stdin": receipt.identity(command / "stdin.bin"),
                   "stdout": receipt.identity(command / "stdout.bin"),
                   "stderr": receipt.identity(command / "stderr.bin")}
            (command / "command.json").write_text(json.dumps(row), encoding="utf-8")
            self.assertEqual(receipt.raw_command(command, row, argv, root, {}, stdin=b"input"),
                             (b"output", b""))
            with self.assertRaisesRegex(ValueError, "stdin bytes"):
                receipt.raw_command(command, row, argv, root, {}, stdin=b"wrong")
            (command / "stdout.bin").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "stdout"):
                receipt.raw_command(command, row, argv, root, {}, stdin=b"input")

    def test_environment_requires_proof_native_matrix_and_linux_sanitizers(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            archive = output / "errors.tar.gz"
            archive.write_bytes(b"archive")
            sha = lambda data: hashlib.sha256(data).hexdigest()
            metadata = archive.with_suffix(archive.suffix + ".json")
            metadata.write_text(json.dumps({"sha256": sha(archive.read_bytes())}), encoding="utf-8")
            env = {"stage0_source_tree_present": False, "command_lookup": {"rustc": None}}
            names = ["frozen_contracts_and_independent_expectations", "oracle_positive_and_negative_controls",
                     "producer_identity", "original_hexadecimal_source_supported", "allocation_exit_controls",
                     "native_products_and_frozen_scenarios", "windows_native_counterparts", "independent_sanitizers",
                     "isolated_build_cache_cleanup", "inputs_unchanged_during_run"]
            native = 200 if sys.platform == "win32" else 192
            windows = 16 if sys.platform == "win32" else 0
            sanitized = 96 if sys.platform == "linux" else 0
            report = {"schema": "yavo-selfhost-errors/1", "status": "passed", "formal": True,
                      "reference_mode": "frozen-fixtures", "bootstrap": {"receipt_sha256": "bootstrap"},
                      "compilers": [{"role": role} for role in receipt.ROLES], "total_native_executions": native,
                      "windows_counterparts": {"executions": windows},
                      "sanitizers": {"executions": sanitized, "status": "passed" if sanitized else "not_applicable"},
                      "checks": [{"id": name, "passed": True} for name in names], "changed_inputs": [],
                      "source_free_before": env, "source_free_after": env}
            proof = {"schema": "yavo-selfhost-errors-verification/1", "status": "passed",
                     "reference_mode": "frozen-fixtures", "bootstrap_receipt_sha256": "bootstrap",
                     "native_executions": native, "windows_counterpart_executions": windows,
                     "sanitizer_executions": sanitized, "cleanup_controls": 4, "oracle_controls": 6,
                     "package": {"metadata_sha256": sha(metadata.read_bytes()), "sha256": sha(archive.read_bytes())}}
            def write(r, p):
                raw = json.dumps(r).encode()
                (output / "receipt.json").write_bytes(raw)
                archive.with_suffix(archive.suffix + ".verification.json").write_text(
                    json.dumps({**p, "application_receipt_sha256": sha(raw)}), encoding="utf-8")
            write(report, proof)
            self.assertEqual(core.check_errors(output, archive, "bootstrap")["errors_native_executions"], native)
            for changes in ({"formal": False}, {"reference_mode": "live-stage0"},
                            {"total_native_executions": native - 1},
                            {"sanitizers": {"executions": 0, "status": "not_applicable"}} if sanitized else
                            {"sanitizers": {"executions": 96, "status": "passed"}},
                            {"checks": report["checks"][:-1]}, {"changed_inputs": ["fixture"]},
                            {"source_free_after": {"stage0_source_tree_present": True, "command_lookup": {}}}):
                write({**report, **changes}, proof)
                with self.assertRaises(ValueError):
                    core.check_errors(output, archive, "bootstrap")
            write(report, {**proof, "native_executions": native - 1})
            with self.assertRaises(ValueError):
                core.check_errors(output, archive, "bootstrap")
            write(report, proof)
            archive.write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                core.check_errors(output, archive, "bootstrap")

    def test_selector_covers_frozen_standard_error_inputs(self):
        selected = set(subprocess.check_output(["git", "ls-files", "-z", "--", *validation_plan.FIXTURE_GATE],
                                               cwd=ROOT).decode("utf-8").split("\0"))
        paths = ["tools/ci/selfhost_errors.py", "tools/ci/core_environment.py", "tools/ci/selfhost_errors_test.py",
                 "selfhost/tests/errors51/io-cases.json", "selfhost/tests/errors51/io-freeze.json",
                 "selfhost/tests/errors55/windows-cases.json", "tools/ci/windows_support_test.py",
                 "tools/ci/csv_sanitize.py", "examples/test-summary/tests/exit_check.h"]
        self.assertFalse(set(paths) - selected)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Source-free producer boundary, raw evidence and scheduling negative controls."""
import hashlib
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import core_environment as core
import system_sanitize as system
import selfhost_sanitize as full
import selfhost_sanitize_receipt as reader
import validation_plan as plan


class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_system_producer_boundary(self):
        path = self.root / "receipt.json"
        for tier, mode, inputs in (("core", "frozen-fixtures", {}),
                                   ("full", "live-stage0", {"stage0": {}})):
            path.write_text(json.dumps({"validation_tier": tier, "reference_mode": mode, "inputs": inputs}))
            with patch.object(core, "inspect", return_value={}), self.assertRaises(ValueError):
                system.qualified_producers(path, {})

    def test_full_requires_explicit_historical_mode(self):
        path = self.root / "receipt.json"
        path.write_text(json.dumps({"schema": "yavo-selfhost-bootstrap/1", "status": "passed",
                                    "failed": 0, "checks_failed": 0, "reference_mode": "live-stage0",
                                    "validation_tier": "full", "inputs": {"stage0": {}}}))
        with self.assertRaisesRegex(ValueError, "explicit historical"):
            full.load_inputs(path)

    def test_system_selection_contract(self):
        mf = system.support.ROOT / "selfhost/tests/cases.json"
        data = {"inputs": {"manifest_sha256": system.support.digest(mf)}}
        cases = system.select_cases(data)
        self.assertEqual({r["id"] for r in cases}, system.SYSTEM_CASES)
        self.assertEqual(len(cases), 7)
        with self.assertRaises(ValueError):
            system.select_cases({"inputs": {"manifest_sha256": "wrong"}})
        with patch.object(system, "SYSTEM_CASES", system.SYSTEM_CASES | {"missing"}):
            with self.assertRaises(ValueError):
                system.select_cases(data)

    def test_sanitizer_scheduling(self):
        policy = {"schema": "yavo-validation-policy/1", "batch": 59, "full_every_batches": 5,
                  "milestone": False, "baseline_commit": "base"}
        self.assertFalse(plan.resolve(policy)["full_sanitizers"])
        result = plan.resolve(policy, sanitizer_changes=True)
        self.assertEqual(result["tier"], "core")
        self.assertTrue(result["full_fixtures"] and result["full_sanitizers"])
        self.assertTrue(plan.resolve({**policy, "batch": 60})["full_sanitizers"])

    def test_compiler_raw_command(self):
        logs = self.root / "commands/probe"
        logs.mkdir(parents=True)
        for name, data in (("stdout", b""), ("stderr", b"")):
            (logs / name).write_bytes(data)
        argv = ["compiler", "check", "input.yv"]
        row = {"argv": argv, "cwd": str(reader.ROOT), "exit_code": 0, "timed_out": False,
               "environment": {"PATH": "", "YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"},
               "stdout": reader.B.bytes_record(b""), "stderr": reader.B.bytes_record(b"")}
        (logs / "command.json").write_text(json.dumps(row))
        self.assertTrue(reader.B.succeeded(reader.compiler_command(self.root, "probe", row, argv)))
        for changes in ({"argv": ["other"]}, {"timed_out": True}, {"environment": {**row["environment"], "PATH": "/usr/bin"}}):
            forged = {**row, **changes}
            (logs / "command.json").write_text(json.dumps(forged))
            with self.assertRaises(ValueError):
                reader.compiler_command(self.root, "probe", forged, argv)
        (logs / "command.json").write_text(json.dumps(row))
        (logs / "stderr").write_bytes(b"forged")
        with self.assertRaises(ValueError):
            reader.compiler_command(self.root, "probe", row, argv)

    def test_system_attestation_rejects_preflight_and_changed_archive(self):
        archive = self.root / "system-sanitize.tar.gz"
        archive.write_bytes(b"archive")
        sha = lambda data: hashlib.sha256(data).hexdigest()
        metadata = archive.with_suffix(archive.suffix + ".json")
        metadata.write_text(json.dumps({"member_prefix": "system-sanitize", "sha256": sha(archive.read_bytes())}))
        witness = archive.with_suffix(archive.suffix + ".verification.json")
        receipt = self.root / "receipt.json"
        env = {"stage0_source_tree_present": False, "command_lookup": {"cargo": None}}
        report = {"schema": "yavo-system-sanitizers/1", "status": "passed", "formal": True,
                  "reference_mode": "frozen-fixtures", "bootstrap_receipt_sha256": "bootstrap",
                  "producers": {"stage1": {}, "stage2": {}}, "interface_executions": 14, "execution_count": 15,
                  "source_free_before": env, "source_free_after": env}
        def publish(row, **changes):
            receipt.write_text(json.dumps(row))
            proof = {"schema": "yavo-system-sanitizers-verification/1", "status": "passed",
                     "reference_mode": "frozen-fixtures", "bootstrap_receipt_sha256": "bootstrap",
                     "receipt_sha256": sha(receipt.read_bytes()), "interface_executions": 14,
                     "runtime_executions": 1, "capability_controls": 3,
                     "package": {"sha256": sha(archive.read_bytes()), "metadata_sha256": sha(metadata.read_bytes())}}
            witness.write_text(json.dumps({**proof, **changes}))
        with patch.object(core.sys, "platform", "linux"):
            publish(report)
            self.assertEqual(core.check_sanitizer_evidence("system-sanitize", self.root, archive, "bootstrap")["interface_executions"], 14)
            for change in ({"formal": False}, {"execution_count": 14}, {"reference_mode": "live-stage0"},
                           {"source_free_after": {**env, "stage0_source_tree_present": True}}):
                publish({**report, **change})
                with self.assertRaises(ValueError):
                    core.check_sanitizer_evidence("system-sanitize", self.root, archive, "bootstrap")
            publish(report, bootstrap_receipt_sha256="stale")
            with self.assertRaises(ValueError):
                core.check_sanitizer_evidence("system-sanitize", self.root, archive, "bootstrap")
            publish(report)
            archive.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                core.check_sanitizer_evidence("system-sanitize", self.root, archive, "bootstrap")


class DiagnosticReplayTests(unittest.TestCase):
    """Archived records must describe the copied driver and each frozen command."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.output = self.root / "json-diagnostics"
        self.work = self.output / "attempt-fixture"
        self.compiler = self.root / "build/yavo-stage2-sanitized"
        self.compiler.parent.mkdir(parents=True)
        self.compiler.write_bytes(b"identical executable bytes\n")
        self.copied = (self.work / "compiler copies 编译器/candidate" /
                       ("yavo selfhost" + reader.C.diagnostic_acceptance.EXE))
        self.copied.parent.mkdir(parents=True)
        self.copied.write_bytes(self.compiler.read_bytes())
        self.acceptance = reader.C.diagnostic_acceptance
        self.identity = self.acceptance.execution.identity
        manifest, self.oracle, _ = self.acceptance.load_effective({})
        self.cases = {case["id"]: case for case in manifest["cases"]}
        _, self.legacy = self.acceptance.load_supplement({})

    def case(self, mode="json"):
        case = self.cases["module_type"]
        directory = self.work / "cases/candidate" / case["id"] / mode
        self.acceptance.materialize(case, directory, self.oracle)
        command_id = "candidate-" + case["id"] + "-" + mode
        logs = self.work / "commands" / command_id
        logs.mkdir(parents=True)
        wanted = (self.oracle.evaluate(case, directory) if mode == "json" else
                  self.oracle.legacy(case, directory))
        stdout = (json.dumps(wanted["document"], ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
                  if mode == "json" else wanted["stdout"].encode())
        (logs / "stdout.bin").write_bytes(stdout)
        (logs / "stderr.bin").write_bytes(wanted["stderr"].encode())
        arguments = (self.oracle.arguments(case, directory) if mode == "json" else
                     ["check", self.oracle.spelling(case, directory)])
        record = {"argv": list(map(str, [self.copied, *arguments])), "cwd": str(directory),
                  "environment": {"YAVO_HOME": str(directory / "missing-toolchain"),
                                  "YAVO_CC": "no-backend-for-check", "YAVO_NO_CACHE": "1",
                                  "YAVO_CACHE_DIR": str(directory / "program-cache"),
                                  **{key: str(directory / "temporary") for key in ("TMPDIR", "TEMP", "TMP")}},
                  "stdin": {"kind": "devnull"}, "timed_out": False, "launch_error": None,
                  "exit_code": wanted["exit"], "stdout": self.identity(logs / "stdout.bin"),
                  "stderr": self.identity(logs / "stderr.bin")}
        row = {"id": case["id"], "driver": "candidate", "mode": mode, "kind": case["kind"],
               "promotion": case.get("promotion"), "command": record, "expected": wanted,
               "passed": True, "failures": [], "files_before": self.acceptance.inventory(directory),
               "files_after": self.acceptance.inventory(directory),
               "snapshot": {"applicable": False, "reader_connected": False, "mutations": [], "errors": []}}
        self.save(row, logs)
        return case, row, logs

    def save(self, row, logs):
        (logs / "command.json").write_text(json.dumps(row["command"]))

    def verify(self, case, row):
        return reader.C.verify_diagnostic_case(case, row, row["mode"], self.work, self.copied,
                                               self.oracle, self.legacy)

    def test_real_copy_path_is_required_and_hash_bound(self):
        candidate = {"work": str(self.work), "drivers": [{"id": "candidate", **self.identity(self.copied)}]}
        self.assertNotEqual(self.compiler, self.copied)
        self.assertEqual(reader.C.verify_diagnostic_driver(candidate, self.compiler, self.output),
                         (self.work, self.copied))
        wrong = copy.deepcopy(candidate)
        wrong["drivers"][0] = {"id": "candidate", **self.identity(self.compiler)}
        with self.assertRaises(ValueError):
            reader.C.verify_diagnostic_driver(wrong, self.compiler, self.output)
        self.copied.write_bytes(b"another executable\n")
        candidate["drivers"][0] = {"id": "candidate", **self.identity(self.copied)}
        with self.assertRaises(ValueError):
            reader.C.verify_diagnostic_driver(candidate, self.compiler, self.output)

    def test_command_copy_path_and_exit_are_replayed(self):
        case, row, logs = self.case()
        self.assertEqual(self.verify(case, row), "candidate-module_type-json")
        for changes in ({"argv": [str(self.compiler), *row["command"]["argv"][1:]]},
                        {"exit_code": 0}, {"cwd": str(self.root)}):
            forged = copy.deepcopy(row)
            forged["command"].update(changes)
            self.save(forged, logs)
            with self.assertRaises(ValueError):
                self.verify(case, forged)
        self.save(row, logs)
        self.assertEqual(self.verify(case, row), "candidate-module_type-json")

    def test_duplicate_and_missing_diagnostic_commands_are_rejected(self):
        expected = {}
        for mode in ("json", "text"):
            case, row, _ = self.case(mode)
            command_id = self.verify(case, row)
            expected[command_id] = {"id": command_id, **row["command"]}
        commands = list(expected.values())
        reader.C.verify_diagnostic_commands(commands, expected)
        for invalid in ([commands[0], commands[0]], commands[:1]):
            with self.assertRaises(ValueError):
                reader.C.verify_diagnostic_commands(invalid, expected)

    def test_changed_output_is_rejected_after_updating_its_hash(self):
        case, row, logs = self.case()
        document = json.loads((logs / "stdout.bin").read_bytes())
        document["diagnostics"][0]["primary"]["end"] += 1
        (logs / "stdout.bin").write_bytes(json.dumps(document, separators=(",", ":")).encode() + b"\n")
        row["command"]["stdout"] = self.identity(logs / "stdout.bin")
        self.save(row, logs)
        with self.assertRaisesRegex(ValueError, "frozen output"):
            self.verify(case, row)

    def test_changed_source_is_rejected_after_successful_output(self):
        case, row, _ = self.case()
        directory = Path(row["command"]["cwd"])
        (directory / case["input"]).write_bytes(b"fn main() {}\n")
        with self.assertRaisesRegex(ValueError, "source or mutation"):
            self.verify(case, row)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Controls for the full-fixtures evidence reader, including the retained command files."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/ci"))
import full_fixture_receipt as reader
import selfhost_driver as driver
import selfhost_sanitize as sanitizer

boot = reader.bootstrap
STAGES = ("stage1-compiler", "stage2-compiler")
ZIG = "locked-zig"


class FixtureReceiptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.source = self.work / "main.yv"
        self.source.write_bytes(b'fn main() { println("ok") }\n')
        self.case = {"id": "probe", "file": "main.yv", "kind": "run",
                     "stdout": "ok\n", "isolated_cwd": True, "environment": {"name": "case"}}
        self.directory = self.work / "programs/probe"
        self.directory.mkdir(parents=True)
        self.row = {"id": "probe", "file": "main.yv", "kind": "run", "passed": True,
                    "source_sha256": boot.digest(self.source)}

    def record(self, label, argv, exit_code=0, out=b"", err=b"", cwd=ROOT, delta=None):
        p = self.work / "commands" / ("probe-" + label)
        p.mkdir(parents=True)
        record = {"argv": list(map(str, argv)), "cwd": str(cwd), "exit_code": exit_code, "timed_out": False,
                  "environment": {"PATH": "", "YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"},
                  "stdout": boot.bytes_record(out), "stderr": boot.bytes_record(err)}
        if delta is not None:
            record["fixture_environment"] = delta
        (p / "stdout").write_bytes(out)
        (p / "stderr").write_bytes(err)
        (p / "command.json").write_text(json.dumps(record), encoding="utf-8")
        return record

    def checks(self, exit_code=0, err=b""):
        for stage, key, label in zip(STAGES, ("subset_check", "stage2_check"), ("subset-check", "stage2-check")):
            self.row[key] = self.record(label, [stage, "check", self.source], exit_code, err=err)

    def verify(self):
        reader.verify_case(self.case, self.row, self.work, STAGES, ZIG, self.source)

    def test_both_real_execution_modes_and_stage2_emission_are_required(self):
        self.checks()
        self.row.update(deterministic_c=True, modes=[])
        for key, label, compiler, name, sha in (
                ("emit", "emit", STAGES[0], "program.c", "generated_c_sha256"),
                ("emit_repeat", "emit-repeat", STAGES[0], "repeat.c", "repeat_c_sha256"),
                ("stage2_emit", "stage2-emit", STAGES[1], "stage2.c", "stage2_c_sha256")):
            target = self.directory / name
            target.write_bytes(b"generated C\n")
            self.row[key] = self.record(label, [compiler, "emit-c", self.source, "-o", target])
            self.row[sha] = boot.digest(target)
        for mode in ("debug", "release"):
            exe = self.directory / ("candidate-" + mode + boot.EXE)
            exe.write_bytes(mode.encode())
            cwd = self.directory / ("candidate-" + mode + "-cwd")
            cwd.mkdir()
            label = mode + "-candidate"
            self.row["modes"].append({
                "mode": mode, "passed": True, "candidate_sha256": boot.digest(exe),
                "candidate_build": self.record(label + "-build", [ZIG, "cc", *boot.CC_FLAGS[mode], "-I",
                                             ROOT / "compiler/runtime", self.directory / "program.c", "-o", exe]),
                "candidate_run": self.record(label + "-run", [exe], out=b"ok\n", cwd=cwd, delta={"name": "case"}),
            })
        self.verify()
        original = copy.deepcopy(self.row)
        self.row["modes"].pop()
        with self.assertRaisesRegex(ValueError, "build modes"):
            self.verify()
        self.row = copy.deepcopy(original)
        self.row["stage2_emit"] = self.row["emit"]
        with self.assertRaisesRegex(ValueError, "command log"):
            self.verify()
        self.row = original
        command = self.row["modes"][0]["candidate_run"]
        logs = self.work / "commands/probe-debug-candidate-run"
        # Even a consistently edited command/output fails the independent frozen expectation.
        command["stdout"] = boot.bytes_record(b"wrong\n")
        (logs / "command.json").write_text(json.dumps(command), encoding="utf-8")
        (logs / "stdout").write_bytes(b"wrong\n")
        with self.assertRaisesRegex(ValueError, "execution"):
            self.verify()

    def test_rejected_outputs_and_primary_diagnostic_are_checked_on_both_stages(self):
        self.case.update(kind="reject", diagnostic="E0102", diagnostic_at=[1, 7])
        self.row.update(kind="reject", observed_diagnostics=["E0102"], stage2_rejection={})
        err = b"main.yv:1:7: E0102: conflict\n"
        self.checks(1, err)
        for prefix, stage, row in (("", STAGES[0], self.row), ("stage2-", STAGES[1], self.row["stage2_rejection"])):
            for state, name in (("new", "rejected-new.c"), ("existing", "rejected.c")):
                path = self.directory / (prefix + name)
                if state == "existing":
                    path.write_bytes(reader.SENTINEL)
                row["emit_rejected_" + state] = self.record(prefix + "reject-" + state,
                                                            [stage, "emit-c", self.source, "-o", path], 1, err=err)
            row.update(no_output_created=True, existing_output_preserved=True)
        self.verify()
        for stage in ("", "stage2-"):
            absent = self.directory / (stage + "rejected-new.c")
            absent.touch()
            with self.assertRaisesRegex(ValueError, "output guards"):
                self.verify()
            absent.unlink()
            existing = self.directory / (stage + "rejected.c")
            existing.write_bytes(b"overwritten")
            with self.assertRaisesRegex(ValueError, "output guards"):
                self.verify()
            existing.write_bytes(reader.SENTINEL)
        probe = self.row["stage2_rejection"]["emit_rejected_new"]
        log = self.work / "commands/probe-stage2-reject-new"
        wrong = b"main.yv:1:7: U0001: previously E0102\n"
        probe["stderr"] = boot.bytes_record(wrong)
        (log / "stderr").write_bytes(wrong)
        (log / "command.json").write_text(json.dumps(probe), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "stage2-reject-new"):
            self.verify()

    def test_unlisted_import_outside_modules_is_bound(self):
        home = self.work / "selfhost"
        tests = home / "tests"
        case = {"file": "methods61/mod_basic/main.yv"}
        helper = tests / "methods61/mod_basic/geom.yv"
        helper.parent.mkdir(parents=True)
        helper.write_bytes(b"pub struct Point { x: int }\n")
        entry = tests / case["file"]
        entry.write_bytes(b"use geom\nfn main() {}\n")
        inputs = {"fixtures": {case["file"]: boot.digest(entry)}, "examples": {}, "source_prefixes": {},
                  "fixture_modules": {str(helper.relative_to(tests)): boot.digest(helper)},
                  "standard_library": {str(p.relative_to(reader.ROOT)): boot.digest(p)
                                       for p in boot.standard_library_sources()}}
        with patch.object(boot, "SELFHOST", home), patch.object(reader, "SELFHOST", home):
            reader.verify_fixture_inputs(inputs, [case])
            unexpected = helper.with_name("shadow.yv")
            unexpected.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "fixture modules"):
                reader.verify_fixture_inputs(inputs, [case])
            unexpected.unlink()
            helper.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "fixture modules"):
                reader.verify_fixture_inputs(inputs, [case])

    def test_standard_library_sources_and_embedder_are_bound(self):
        root = self.work / "standard-snapshot"
        home = root / "selfhost"
        standard = root / "std/strings.yv"
        generator = root / "tools/seed/embed_std.py"
        standard.parent.mkdir(parents=True)
        generator.parent.mkdir(parents=True)
        standard.write_bytes(b"pub fn length(s: str) -> int { return s.len() }\n")
        generator.write_bytes(b"# embedded source generator\n")
        sources = {str(p.relative_to(root)): boot.digest(p) for p in (standard, generator)}
        inputs = {"fixtures": {}, "examples": {}, "source_prefixes": {}, "fixture_modules": {},
                  "standard_library": sources}
        with patch.object(boot, "ROOT", root), patch.object(reader, "ROOT", root), \
                patch.object(boot, "SELFHOST", home), patch.object(reader, "SELFHOST", home):
            reader.verify_fixture_inputs(inputs, [])
            for source in (standard, generator):
                original = source.read_bytes()
                source.write_bytes(original + b"changed\n")
                with self.assertRaisesRegex(ValueError, "standard library"):
                    reader.verify_fixture_inputs(inputs, [])
                source.write_bytes(original)
            added = standard.with_name("added.yv")
            added.write_bytes(b"pub struct Added {}\n")
            with self.assertRaisesRegex(ValueError, "standard library"):
                reader.verify_fixture_inputs(inputs, [])
            added.unlink()
            inputs["standard_library"] = {}
            with self.assertRaisesRegex(ValueError, "standard library"):
                reader.verify_fixture_inputs(inputs, [])

    def test_sanitizer_requires_full_frozen_qualification_and_reference_vectors_stay_live(self):
        receipt = {"schema": "yavo-selfhost-bootstrap/1", "status": "passed", "failed": 0, "checks_failed": 0,
                   "reference_mode": "frozen-fixtures", "validation_tier": "core", "inputs": {}}
        path = self.work / "receipt.json"
        path.write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "complete semantic inventory"):
            sanitizer.load_inputs(path)
        receipt["validation_tier"] = "full-fixtures"
        path.write_text(json.dumps(receipt), encoding="utf-8")
        with patch.object(sanitizer.core_environment, "inspect", return_value={}), \
                patch.object(driver, "bootstrap_drivers", side_effect=ValueError("incomplete frozen replay")) as replay:
            with self.assertRaisesRegex(ValueError, "incomplete frozen replay"):
                sanitizer.load_inputs(path)
            replay.assert_called_once_with(path, {})
        with self.assertRaisesRegex(ValueError, "requires a live Rust"):
            driver.live_reference(receipt, "reference vectors")

    def test_full_inventory_and_tier_cannot_be_replaced_by_a_selection(self):
        second = {**self.case, "id": "extra"}
        expected = [self.case, second]
        receipt = {"cases": expected, "total": 2, "passed": 2, "failed": 0, "case_counts": {"run": 2}}
        reader.verify_inventory(receipt, expected)
        for rows in ([self.case], [self.case, self.case], list(reversed(expected))):
            with self.assertRaisesRegex(ValueError, "manifest"):
                reader.verify_inventory({**receipt, "cases": rows}, expected)
        frozen = {"inputs": {}, "validation_tier": "full-fixtures", "reference_mode": "frozen-fixtures"}
        self.assertEqual(driver.reference_mode(frozen), "frozen-fixtures")
        for change in ({"validation_tier": "full"}, {"inputs": {"stage0": {}}},
                       {"reference_mode": "live-stage0", "inputs": {"stage0": {}}}):
            with self.assertRaises(ValueError):
                driver.reference_mode({**frozen, **change})


if __name__ == "__main__":
    unittest.main()

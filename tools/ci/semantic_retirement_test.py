#!/usr/bin/env python3
"""Negative controls for frozen original predicates and narrowly scoped dispositions."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

import semantic_retirement as gate
import semantic_retirement_receipt as receipt


class SemanticRetirementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = gate.frozen_inputs({})
        cls.cases = {case["id"]: case for case in cls.manifest["cases"]}
        spec = importlib.util.spec_from_file_location("semantic_test_extractor", gate.FIXTURES / "extract.py")
        cls.extractor = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.extractor)

    def record(self, code=1):
        return {"exit_code": code, "timed_out": False, "launch_error": None}

    def document(self, *codes, count=None, severity="ERROR"):
        return {"error_count": len(codes) if count is None else count,
                "diagnostics": [{"code": code, "severity": severity} for code in codes]}

    def check(self, identifier, document, record=None):
        return gate.check_output(self.cases[identifier], self.record() if record is None else record,
                                 json.dumps(document).encode("utf-8"))

    def test_exact_selected_original_tests_and_matrix(self):
        inventory = self.manifest["inventory"]
        self.assertEqual({"selfhost_blockers": 7, "borrow_provenance": 9, "generic_instances": 6,
                          "index_assignment": 6, "mutref_returns": 5, "arena": 3},
                         {suite: row["tests"] for suite, row in inventory.items()})
        self.assertEqual(154, sum(row["checks"] for row in inventory.values()))
        self.assertEqual(13, sum(row["run_programs"] for row in inventory.values()))
        self.assertEqual(308, receipt.COUNTS["checks"])
        self.assertEqual(52, receipt.COUNTS["native"])
        self.assertEqual(167, len(self.cases))

    def test_supplemental_dereference_cases_do_not_change_original_inventory(self):
        self.assertEqual(167, len(self.manifest["cases"]))
        extra = self.manifest["supplemental"]
        self.assertIs(False, extra["original_suite"])
        self.assertIs(False, extra["candidate_output_used"])
        self.assertEqual(["place-deref-order", "place-deref-read", "place-deref-readonly", "place-deref-borrowed"],
                         [case["id"] for case in extra["cases"]])
        self.assertEqual(172, len(gate.all_cases(self.manifest)))
        self.assertEqual({"inputs": 4, "checks": 4, "run_programs": 2, "native": 8, "emissions": 4, "builds": 8}, receipt.COUNTS["supplemental"])

    def test_original_fix_unit_vectors_are_separate_and_include_successful_deduplication(self):
        units = self.manifest["source_units"]
        self.assertEqual(8, len(units["vectors"]))
        duplicate = units["vectors"][1]
        self.assertEqual(duplicate["edits"][0], duplicate["edits"][1])
        self.assertEqual({"kind": "ok", "text": "Abc"}, duplicate["expected"])
        self.assertEqual(["ok", "ok", "error", "error", "error", "error", "error", "error"],
                         [row["expected"]["kind"] for row in units["vectors"]])
        self.assertEqual(32, receipt.COUNTS["source_units"]["assertion_evaluations"])
        self.assertEqual(167, len(self.manifest["cases"]))

    def test_direct_fix_helper_closure_is_the_current_product_source(self):
        copied = gate.copies(self.manifest)
        self.assertEqual(gate.ROOT / "selfhost/fix_edits.yv", copied["source_units/fix_edits.yv"])
        self.assertEqual(gate.ROOT / "selfhost/digest.yv", copied["source_units/digest.yv"])
        self.assertEqual(gate.ROOT / "selfhost/support.yv", copied["source_units/support.yv"])
        case = self.manifest["source_units"]["cases"][0]
        self.assertEqual(Path("captured/source_units/fix-edits.yv"), gate.case_source(case, Path("captured")))
        self.assertEqual(gate.FIXTURES / self.manifest["cases"][0]["file"],
                         gate.case_source(self.manifest["cases"][0], Path("captured")))

    def test_fix_unit_partial_or_reordered_results_cannot_pass(self):
        case = self.manifest["source_units"]["cases"][0]
        expected = case["expected"]["stdout"].encode()
        gate.run_output(case, self.record(0), expected, b"")
        for output in (expected.replace(b"ok:1", b"err:1"), expected.replace(b"err:7\n", b""),
                       expected.replace(b"err:2\nerr:3", b"err:3\nerr:2")):
            with self.assertRaises(ValueError):
                gate.run_output(case, self.record(0), output, b"")

    def test_generated_direct_helper_harness_cannot_be_replaced_with_constant_output(self):
        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory) / "semantic104"
            shutil.copytree(gate.FIXTURES, copied)
            source = copied / "source_units/fix-edits.yv"
            source.write_text('fn main() { println("ok:0") }\n', encoding="utf-8")
            with mock.patch.object(gate, "FIXTURES", copied), self.assertRaises(ValueError):
                gate.frozen_inputs({})

    def test_supplemental_order_counts_each_effect_once(self):
        case = self.manifest["supplemental"]["cases"][0]
        gate.run_output(case, self.record(0), b"rhs\nborrow\nindex\n7\n", b"")
        for out in (b"borrow\nrhs\nindex\n7\n", b"rhs\nborrow\nborrow\nindex\n7\n", b"rhs\nborrow\nindex\n1\n"):
            with self.assertRaises(ValueError):
                gate.run_output(case, self.record(0), out, b"")

    def test_supplemental_readonly_and_active_borrow_rejections_remain_distinct(self):
        for case, code in zip(self.manifest["supplemental"]["cases"][2:], ("E0101", "E0102")):
            gate.check_output(case, self.record(), json.dumps(self.document(code)).encode())
            for wrong in ("U0001", "E0102" if code == "E0101" else "E0101"):
                with self.assertRaises(ValueError):
                    gate.check_output(case, self.record(), json.dumps(self.document(wrong)).encode())

    def test_full_original_mutref_and_arena_are_retained_beyond_selected_scope(self):
        for suite, retained, selected in (("mutref_returns", 6, 5), ("arena", 6, 3)):
            original = self.manifest["originals"][suite]
            self.assertEqual(retained, len(original["tests"]))
            self.assertEqual(selected, len(original["selected_tests"]))
        self.assertNotIn("complex_receiver_fix_remains_candidate_only_and_changes_order_explicitly",
                         self.manifest["originals"]["mutref_returns"]["selected_tests"])

    def test_external_fixture_bytes_are_original_inputs(self):
        for key, identifier in (("frozen_complex_receiver", "mutref-16"), ("arena_sync", "arena-35")):
            original = gate.FIXTURES / self.manifest["external"][key]["file"]
            self.assertEqual(original.read_bytes(), (gate.FIXTURES / self.cases[identifier]["file"]).read_bytes())

    def test_source_change_cannot_redefine_expectations(self):
        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory) / "semantic104"
            shutil.copytree(gate.FIXTURES, copied)
            source = copied / self.cases["mutref-06"]["file"]
            source.write_bytes(source.read_bytes() + b"\n// changed original\n")
            with mock.patch.object(gate, "FIXTURES", copied), self.assertRaises(ValueError):
                gate.frozen_inputs({})

    def test_rust_scanner_preserves_raw_braces_escapes_and_ignores_comments(self):
        original = '// "ignored"\nlet a = r##"fn f() { println("quoted") }"##; let b = "x\\n\\u{754c}";'
        self.assertEqual(['fn f() { println("quoted") }', "x\n界"], self.extractor.values(original))
        text = '#[test]\nfn original() { let a = r#"} #[test] fn fake() {}"#; }'
        self.assertEqual(["original"], list(self.extractor.tests(text)))

    def test_nested_original_loop_expansions_remain_distinct(self):
        late = [row for row in self.cases.values() if row["test"] == "late_recursive_owned_instances_match_early_move_and_copy_rules"]
        self.assertEqual(4, len(late))
        self.assertEqual(4, len({row["sha256"] for row in late}))
        self.assertEqual({"E0401", "E0001"}, {row["expected"]["errors_exact"][0] for row in late})

    def test_only_two_original_panic_shadowing_dispositions_exist(self):
        selected = [row for row in self.cases.values() if "disposition" in row]
        self.assertEqual(["blockers-03", "blockers-04"], [row["id"] for row in selected])
        for row in selected:
            self.assertEqual(["E0001", "E0013"], row["expected"]["errors_contains"])
            self.check(row["id"], self.document("E0001"))

    def test_first_error_disposition_cannot_accept_other_or_extra_errors(self):
        for codes in ((), ("E0013",), ("E0001", "E0013"), ("U0001",)):
            with self.assertRaises(ValueError):
                self.check("blockers-03", self.document(*codes))
        with self.assertRaises(ValueError):
            self.check("blockers-04", self.document("E0001", count=2))

    def test_disposition_cannot_migrate_to_another_case_or_be_broadened(self):
        for mutation in (lambda c: c.update(id="blockers-05"),
                         lambda c: c["disposition"]["expected"].update(errors_exact=[]),
                         lambda c: c["expected"].update(errors_contains=["E0001"])):
            case = copy.deepcopy(self.cases["blockers-03"])
            mutation(case)
            with self.assertRaises(ValueError):
                gate.check_contract(case)

    def test_original_required_codes_reject_subset_fallback(self):
        self.check("borrow-19", self.document("E0303"))
        for codes in (("U0001",), ("E0001",), ("E0303", "U0001")):
            with self.assertRaises(ValueError):
                self.check("borrow-19", self.document(*codes))

    def test_mutref_forbids_fallback_errors_without_inventing_warning_restriction(self):
        document = self.document("E0014")
        document["diagnostics"].append({"code": "U0001", "severity": "WARNING"})
        self.check("mutref-06", document)
        document["diagnostics"][-1]["severity"] = "ERROR"
        with self.assertRaises(ValueError):
            self.check("mutref-06", document)

    def test_arena_forbids_any_original_fallback_diagnostic(self):
        document = self.document("E0102")
        self.check("arena-03", document)
        document["diagnostics"].append({"code": "E0020", "severity": "WARNING"})
        with self.assertRaises(ValueError):
            self.check("arena-03", document)

    def test_generic_exact_error_sequence_rejects_duplicate_or_other_errors(self):
        case = next(c for c in self.cases.values() if c["suite"] == "generic_instances" and c["expected"].get("errors_exact") == ["E0017"])
        self.check(case["id"], self.document("E0017"))
        for codes in (("E0017", "E0017"), ("E0017", "E0001"), ("E0001",)):
            with self.assertRaises(ValueError):
                self.check(case["id"], self.document(*codes))

    def test_generic_diagnostic_count_includes_every_severity(self):
        case = next(c for c in self.cases.values() if c["expected"].get("diagnostic_counts") == {"E0017": 1})
        document = self.document("E0017")
        self.check(case["id"], document)
        document["diagnostics"].append({"code": "E0017", "severity": "WARNING"})
        with self.assertRaises(ValueError):
            self.check(case["id"], document)

    def test_frozen_complex_receiver_requires_one_conflict_and_original_fix_id(self):
        document = self.document("E0403")
        document["diagnostics"][0]["fixes"] = [{"id": "hoist-argument"}]
        self.check("mutref-16", document)
        for mutate in (lambda d: d.update(error_count=2),
                       lambda d: d["diagnostics"][0].update(code="E0102"),
                       lambda d: d["diagnostics"][0].update(fixes=[])):
            changed = copy.deepcopy(document)
            mutate(changed)
            with self.assertRaises(ValueError):
                self.check("mutref-16", changed)

    def test_zero_exit_or_warning_cannot_substitute_required_error(self):
        with self.assertRaises(ValueError):
            self.check("mutref-06", self.document("E0014"), self.record(0))
        with self.assertRaises(ValueError):
            self.check("mutref-06", self.document("E0014", severity="WARNING"))

    def test_timeout_launch_failure_and_bool_exit_are_rejected(self):
        for update in ({"timed_out": True}, {"launch_error": "injected"}, {"exit_code": True}):
            record = self.record()
            record.update(update)
            with self.assertRaises(ValueError):
                self.check("mutref-06", self.document("E0014"), record)

    def test_raw_json_must_be_utf8_object_and_error_count_must_be_integer(self):
        for raw in (b"\xff", b"[]", b"not-json"):
            with self.assertRaises((ValueError, UnicodeError)):
                gate.check_output(self.cases["mutref-16"], self.record(), raw)
        document = self.document("E0403", count=True)
        document["diagnostics"][0]["fixes"] = [{"id": "hoist-argument"}]
        with self.assertRaises(ValueError):
            self.check("mutref-16", document)

    def test_original_native_contract_retains_allocation_modes_and_exact_outputs(self):
        for case in self.cases.values():
            if case["kind"] != "run":
                continue
            expected = case["expected"]
            self.assertEqual(["debug", "release"], expected["modes"])
            self.assertIs(True, expected["alloc_check"])
            stdout = expected["stdout"].encode("utf-8")
            gate.run_output(case, self.record(0), stdout, b"")
            for record, out, err in ((self.record(102), stdout, b""), (self.record(0), stdout + b"\n", b""),
                                     (self.record(0), stdout, b"yavo alloc-check: leaked\n")):
                with self.assertRaises(ValueError):
                    gate.run_output(case, record, out, err)


if __name__ == "__main__":
    unittest.main()

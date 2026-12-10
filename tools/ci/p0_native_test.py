#!/usr/bin/env python3
"""Negative controls for ordinary-driver allocation evidence, not C-only runs."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

import p0_native as gate


class NativeP0Tests(unittest.TestCase):
    def record(self, code=0):
        return {"exit_code": code, "timed_out": False, "launch_error": None}

    def test_original_50_normal_and_15_panic_inventory_retained(self):
        contract, cases = gate.initial_inputs({})
        self.assertEqual(65, len(cases))
        self.assertEqual("devnull", contract["execution"]["stdin"])
        self.assertEqual(str(gate.ROOT / "compiler"), contract["execution"]["cwd"])
        self.assertEqual(50, sum(case["kind"] == "run" for case in cases))
        self.assertEqual(15, sum(case["kind"] == "panic" for case in cases))

    def test_exit_zero_alone_does_not_pass_frozen_outputs(self):
        case = {"entry": "probe.yv", "expected": {"stdout": "exact\n", "stderr": "", "exit_code": 0, "panic": None}}
        gate.matches(case, self.record(), b"exact\n", b"")
        for out, err in ((b"", b""), (b"exact\n", b"alloc-check: ignored\n"), (b"exact\n", b"diagnostic")):
            with self.assertRaises(ValueError):
                gate.matches(case, self.record(), out, err)

    def test_nonzero_allocation_exit_fails_even_with_right_stdout(self):
        case = {"entry": "probe.yv", "expected": {"stdout": "exact\n", "stderr": "", "exit_code": 0, "panic": None}}
        with self.assertRaises(ValueError):
            gate.matches(case, self.record(102), b"exact\n", b"")

    def test_leak_and_underflow_controls_require_counter_failure(self):
        for name, message in (("leak", b"yavo alloc-check: 1 heap block(s) still alive at exit\n"),
                              ("underflow", b"yavo alloc-check: a heap block was freed twice\n")):
            gate.control_matches(name, self.record(102), b"", message)
            for record, err in ((self.record(), message), (self.record(102), b"unrelated abort\n")):
                with self.assertRaises(ValueError):
                    gate.control_matches(name, record, b"", err)

    def synthetic_witness(self, root):
        header = root / "compiler/runtime/yavo_rt.h"
        header.parent.mkdir(parents=True)
        header.write_bytes(b"fixed runtime header\n")
        place = root / "case"
        (place / "temporary").mkdir(parents=True)
        directory = place / "witness"
        directory.mkdir()
        emitted = place / "build.c"
        emitted.write_bytes(b"fixed emitted C\n")
        (directory / "input.c").write_bytes(emitted.read_bytes())
        (directory / "yavo_rt.h").write_bytes(header.read_bytes())
        zig, binary, private = root / "zig", place / "probe", place / "temporary/yavo-selfhost-random"
        argv = [str(zig), *gate.backend_flags("debug"), "-I", str(private), str(private / "main.c"), "-o", str(binary)]
        self.fields(directory / "argv.bin", argv)
        self.fields(directory / "cwd.bin", [str(root / "compiler")])
        return place, zig, binary, emitted, argv

    def fields(self, path, values):
        path.write_bytes(b"".join(struct.pack("<I", len(value.encode())) + value.encode() for value in values))

    def test_actual_backend_flags_cannot_omit_allocation_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            place, zig, binary, emitted, argv = self.synthetic_witness(root)
            with mock.patch.object(gate, "ROOT", root):
                gate.witness(place, zig, binary, emitted, "debug")
                argv[4] = "-DYV_OTHER_CHECK"
                self.fields(place / "witness/argv.bin", argv)
                with self.assertRaises(ValueError):
                    gate.witness(place, zig, binary, emitted, "debug")

    def test_debug_receipt_cannot_substitute_release_backend(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            place, zig, binary, emitted, argv = self.synthetic_witness(root)
            argv[5:7] = ["-O2", "-s"]
            self.fields(place / "witness/argv.bin", argv)
            with mock.patch.object(gate, "ROOT", root), self.assertRaises(ValueError):
                gate.witness(place, zig, binary, emitted, "debug")

    def test_compiled_private_c_and_runtime_must_match_reviewed_bytes(self):
        for name in ("input.c", "yavo_rt.h"):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                place, zig, binary, emitted, _ = self.synthetic_witness(root)
                (place / "witness" / name).write_bytes(b"different but valid C\n")
                with mock.patch.object(gate, "ROOT", root), self.assertRaises(ValueError):
                    gate.witness(place, zig, binary, emitted, "debug")

    def test_backend_cwd_must_retain_original_package_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            place, zig, binary, emitted, _ = self.synthetic_witness(root)
            self.fields(place / "witness/cwd.bin", [str(root)])
            with mock.patch.object(gate, "ROOT", root), self.assertRaises(ValueError):
                gate.witness(place, zig, binary, emitted, "debug")

    def test_private_temporary_residue_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            place, zig, binary, emitted, _ = self.synthetic_witness(root)
            (place / "temporary/unremoved.c").write_bytes(b"residue")
            with mock.patch.object(gate, "ROOT", root), self.assertRaises(ValueError):
                gate.witness(place, zig, binary, emitted, "debug")


    def test_panic_requires_original_category_position_and_101(self):
        case = {"entry": "panic.yv", "expected": {"stdout": "", "stderr": "", "exit_code": 101,
                "panic": {"category": "bounds", "line": 7, "column": 13}}}
        correct = b"yavo panic [bounds] at /native/original.yv:7:13: out of bounds\n"
        gate.matches(case, self.record(101), b"", correct)
        for code, err in ((0, correct), (102, correct), (101, correct.replace(b"bounds]", b"assert]")),
                          (101, correct.replace(b":7:13:", b":7:12:")), (101, b"unrelated abort\n"),
                          (101, correct + b"yavo alloc-check: leak\n")):
            with self.assertRaises(ValueError):
                gate.matches(case, self.record(code), b"", err)

    def test_first_panic_line_cannot_be_hidden_by_a_second_matching_line(self):
        case = {"entry": "panic.yv", "expected": {"stdout": "", "stderr": "", "exit_code": 101,
                "panic": {"category": "bounds", "line": None, "column": None}}}
        with self.assertRaises(ValueError):
            gate.matches(case, self.record(101), b"", b"yavo panic [assert] at file:1:1: fail\nyavo panic [bounds] at file:2:2: fail\n")

    def test_diagnostic_originals_and_dispositions_are_counted_separately(self):
        manifest = gate.diagnostics.inventory({})
        self.assertEqual(113, len(manifest["cases"]))
        self.assertEqual(40, sum(len(c["original"]["errors"]) > 1 for c in manifest["cases"]))
        self.assertEqual(22, sum(c.get("disposition", {}).get("kind") == "accepted-full103-diagnostic-disposition" for c in manifest["cases"]))
        self.assertEqual(1, sum(c.get("disposition", {}).get("kind") == "restored-original-box-with-historical-warning-disposition" for c in manifest["cases"]))
        self.assertEqual(19, sum(c.get("disposition", {}).get("kind") == "source-first-error-projection" for c in manifest["cases"]))

    def test_box_category_is_restored_from_original_rust_not_old_subset_rejection(self):
        manifest = gate.diagnostics.inventory({})
        box = next(c for c in manifest["cases"] if c["entry"].endswith("/errors_box.yv"))
        self.assertEqual("E0102 22:23", box["header_error_order"][0])
        self.assertEqual(["E0102 22:23"], box["accepted"]["errors"])
        self.assertEqual(["W0001 38:9"], box["original"]["warnings"])
        self.assertEqual([], box["accepted"]["warnings"])
        changed = copy.deepcopy(box)
        changed["header_error_order"][0] = "U0001 22:23"
        with self.assertRaises(ValueError):
            gate.diagnostics.accepted(changed, {"exit": 1, "errors": ["U0001 22:23"], "warnings": []})

    def diagnostic_document(self):
        return {"schema": "yavo-diagnostics/p0", "frontend": "selfhost", "diagnostic_mode": "first-error",
                "error_count": 1, "warning_count": 1, "diagnostics": [
                    {"code": "E0102", "severity": "ERROR", "line": 7, "column": 13, "primary": {"line": 7, "column": 13}},
                    {"code": "W0001", "severity": "WARNING", "line": 9, "column": 2, "primary": {"line": 9, "column": 2}}]}

    def test_diagnostic_vector_preserves_warning_and_primary_columns(self):
        document = self.diagnostic_document()
        self.assertEqual({"exit": 1, "errors": ["E0102 7:13"], "warnings": ["W0001 9:2"]},
                         gate.diagnostics.vector(self.record(1), json.dumps(document).encode()))
        for mutate in (lambda d: d["diagnostics"].pop(), lambda d: d["diagnostics"][0].update(column=12),
                       lambda d: d["diagnostics"][0].update(severity="WARNING"), lambda d: d.update(error_count=True)):
            changed = copy.deepcopy(document)
            mutate(changed)
            with self.assertRaises(ValueError):
                gate.diagnostics.vector(self.record(1), json.dumps(changed).encode())

    def test_diagnostic_exit_timeout_and_json_corruption_cannot_pass(self):
        document = json.dumps(self.diagnostic_document()).encode()
        for record in (self.record(0), self.record(101), {**self.record(1), "timed_out": True},
                       {**self.record(1), "launch_error": "injected"}, self.record(True)):
            with self.assertRaises(ValueError):
                gate.diagnostics.vector(record, document)
        for raw in (b"[]", b"invalid", b"\xff"):
            with self.assertRaises((ValueError, UnicodeError)):
                gate.diagnostics.vector(self.record(1), raw)

    def test_diagnostic_matches_rejects_any_extra_or_wrong_location(self):
        document = self.diagnostic_document()
        case = {"entry": "compiler/tests/p0/probe.yv", "source": {"sha256": "original"},
                "accepted": {"exit": 1, "errors": ["E0102 7:13"], "warnings": ["W0001 9:2"]}}
        document.update(file=str(gate.ROOT / case["entry"]), source_sha256="original")
        gate.diagnostics.matches(case, self.record(1), json.dumps(document).encode(), b"")
        for mutate in (lambda d: d["diagnostics"].append(copy.deepcopy(d["diagnostics"][0])),
                       lambda d: d["diagnostics"][0].update(code="E0101"),
                       lambda d: d.update(source_sha256="candidate")):
            changed = copy.deepcopy(document)
            mutate(changed)
            with self.assertRaises(ValueError):
                gate.diagnostics.matches(case, self.record(1), json.dumps(changed).encode(), b"")

    def test_header_multisets_preserve_duplicates_and_declaration_order(self):
        original, order = gate.diagnostics.headers(b"// expect-error: E0301 8:2\n// expect-error: E0102 3:4\n// expect-error: E0301 8:2\n// expect-warning: W0001 9:1\nfn main() {}\n")
        self.assertEqual(["E0301 8:2", "E0102 3:4", "E0301 8:2"], order)
        self.assertEqual(["E0102 3:4", "E0301 8:2", "E0301 8:2"], original["errors"])


if __name__ == "__main__":
    unittest.main()

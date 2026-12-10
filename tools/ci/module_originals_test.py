#!/usr/bin/env python3
import copy
from pathlib import Path
import tempfile
import unittest

import module_originals as gate
from selfhost_modulelinks import Runner


class OriginalModuleControls(unittest.TestCase):
    def test_complete_original_inventory_is_bound(self):
        manifest = gate.contract()
        self.assertEqual(len(manifest["inputs"]), 63)
        self.assertEqual(len({row["test"] for row in manifest["cases"]}), 14)
        self.assertEqual(len(manifest["separate_existing_contracts"]), 3)

    def test_archive_keeps_original_inputs_and_rejects_missing_or_modified_preimage(self):
        manifest = gate.contract()
        case = next(c for c in manifest["cases"] if c["kind"] == "allocations-change")
        expected_names = {"manifest.json", "original.txt", *manifest["inputs"]}
        with tempfile.TemporaryDirectory(prefix="module-input-archive-") as tmp:
            work = Path(tmp)
            report = {}
            zig = work / "toolchains" / "locked" / "zig"
            gate.exercise(work, report, [], zig, Runner(work, report, False), "")
            self.assertEqual({p.relative_to(work / "inputs").as_posix()
                              for p in (work / "inputs").rglob("*") if p.is_file()}, expected_names)
            self.assertEqual(set(report["artifacts"]), {"original-input/" + name for name in expected_names})
            gate.exercise(work, report, [], zig, Runner(work, report, True), "")
            original = work / "inputs" / case["directory"] / "lib.yv"
            data = original.read_bytes()
            self.assertIn(b'"text"', data)
            original.unlink()
            with self.assertRaises(ValueError):
                gate.exercise(work, report, [], zig, Runner(work, report, True), "")
            original.write_bytes(data.replace(b'"text"', b'"more"'))
            with self.assertRaises(ValueError):
                gate.exercise(work, report, [], zig, Runner(work, report, True), "")

    def test_unicode_scalar_offset_cannot_replace_original_byte_offset(self):
        source = '// 中文 é\npub fn broken() -> int {\n    return missing\n}\n'.encode()
        path = Path('/project/lib.yv')
        at = source.index(b'missing')
        record = {"diagnostics": [{"severity": "ERROR", "code": "E0010", "message": "unknown missing",
                                  "file": path.as_posix(), "line": 3, "column": 12,
                                  "primary": {"start": at, "end": at + 7}, "fixes": []}]}
        gate.utf8_location(record, source, path)
        for field, value in (("file", "lib.yv"), ("line", 4), ("column", 13), ("fixes", [{"id": "invented"}])):
            candidate = copy.deepcopy(record)
            candidate["diagnostics"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                gate.utf8_location(candidate, source, path)
        candidate = copy.deepcopy(record)
        candidate["diagnostics"][0]["primary"]["start"] = source.decode().index('missing')
        with self.assertRaises(ValueError):
            gate.utf8_location(candidate, source, path)

    def test_a_generic_unsupported_error_cannot_replace_visibility(self):
        with self.assertRaises(ValueError):
            gate.diagnostics({"diagnostics": [{"severity": "ERROR", "code": "U0001"}]}, "E0010")

    def test_allocation_locations_require_dependency_bytes(self):
        source = '// 中文 é\npub fn make() -> String {\n    return "text".toString()\n}\n'.encode()
        path = Path('/project/lib.yv'); start = source.index(b'"text"')
        record = {"status": "may_alloc", "subject": "lib.make",
                  "sources": [{"relative_path": "main.yv"}, {"relative_path": "lib.yv", "sha256": gate.support.sha(source)}],
                  "operations": [{"location": {"file": path.as_posix(), "line": 3, "start": start, "end": start + 6}}]}
        gate.allocation_locations(record, source, path)
        candidate = copy.deepcopy(record)
        candidate["sources"][1]["sha256"] = '0' * 64
        with self.assertRaises(ValueError):
            gate.allocation_locations(candidate, source, path)
        candidate = copy.deepcopy(record)
        candidate["operations"][0]["location"].update(start=0, end=3)
        with self.assertRaises(ValueError):
            gate.allocation_locations(candidate, source, path)


if __name__ == '__main__':
    unittest.main(verbosity=2)

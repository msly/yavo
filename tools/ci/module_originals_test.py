#!/usr/bin/env python3
import copy
from pathlib import Path
import unittest

import module_originals as gate


class OriginalModuleControls(unittest.TestCase):
    def test_complete_original_inventory_is_bound(self):
        manifest = gate.contract()
        self.assertEqual(len(manifest["inputs"]), 63)
        self.assertEqual(len({row["test"] for row in manifest["cases"]}), 14)
        self.assertEqual(len(manifest["separate_existing_contracts"]), 3)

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

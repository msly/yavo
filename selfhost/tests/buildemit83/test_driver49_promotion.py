#!/usr/bin/env python3
"""Controls for the single driver49 build --emit-c promotion."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools/ci"))
import selfhost_driver as driver


class BuildExportPromotion(unittest.TestCase):
    def test_only_original_build_export_case_changes(self):
        frozen = driver.frozen_inputs({})
        effective, detail = driver.promote_buildemit(frozen, {})
        self.assertEqual(detail["ids"], ["usage_build_emit_c_boundary"])
        expected = next(c["expected"] for c in frozen["cases"] if c["id"] == "build_default_name")
        for old, new in zip(frozen["cases"], effective["cases"], strict=True):
            if old["id"] != "usage_build_emit_c_boundary":
                self.assertEqual(old, new)
                continue
            self.assertEqual(old["arguments"], new["arguments"])
            self.assertEqual(old["expected"]["exit"], 2)
            self.assertEqual(new["expected"], expected)
            self.assertEqual(new["kind"], "real_build")
            self.assertTrue(new["default_output"])
            self.assertEqual(new["export_c"], detail["expected_standalone_c"])
            self.assertNotEqual(new["export_c"], detail["prior_standalone_c"])

    def test_changed_old_argv_or_frozen_c_record_is_rejected(self):
        frozen = driver.frozen_inputs({})
        changed = copy.deepcopy(frozen)
        old = next(c for c in changed["cases"] if c["id"] == "usage_build_emit_c_boundary")
        old["arguments"].append("--release")
        with self.assertRaisesRegex(ValueError, "overlaps"):
            driver.promote_buildemit(changed, {})
        record = json.loads(driver.BUILDEMIT_PROMOTION.read_bytes())
        record["prior_standalone_c"]["windows"]["sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "legacy-promotions.json"
            path.write_text(json.dumps(record), encoding="utf-8")
            with patch.object(driver, "BUILDEMIT_PROMOTION", path):
                with self.assertRaisesRegex(ValueError, "promotion record differs"):
                    driver.promote_buildemit(frozen, {})


if __name__ == "__main__":
    unittest.main()

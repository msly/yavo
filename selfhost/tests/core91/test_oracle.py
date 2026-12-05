"""Adversarial controls for the independent Core fixture oracle."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SELFHOST = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SELFHOST))
import bootstrap


def result(code, stdout=b"", stderr=b"", timed_out=False):
    return {"record": {"exit_code": code, "timed_out": timed_out}, "stdout": stdout, "stderr": stderr}


class FixtureOracleTests(unittest.TestCase):
    def test_source_identity_is_checked_before_a_case_runs(self):
        source = b"fn main() { println(missing) }\n"
        case = {"id": "unknown_name", "file": "input.yv", "kind": "reject", "diagnostic": "E0010",
                "source_sha256": hashlib.sha256(source).hexdigest(), "diagnostic_at": [1, 21]}
        with tempfile.TemporaryDirectory() as tmp:
            selfhost = Path(tmp)
            tests = selfhost / "tests"
            tests.mkdir()
            (tests / "cases.json").write_text(json.dumps({"schema": "yavo-selfhost-cases/1", "cases": [case]}),
                                              encoding="utf-8")
            fixture = tests / "input.yv"
            fixture.write_bytes(source)
            with patch.object(bootstrap, "SELFHOST", selfhost):
                self.assertEqual(bootstrap.validate_cases(), [case])
                fixture.write_bytes(source.replace(b"missing", b"changed"))
                with self.assertRaises(ValueError):
                    bootstrap.validate_cases()

    def test_rejection_matches_the_primary_code_and_authored_position(self):
        expected = {"kind": "reject", "diagnostic": "E0010", "diagnostic_at": [1, 21]}
        diagnostic = b"input.yv:1:21: E0010: unknown local 'missing'\n"
        self.assertTrue(bootstrap.fixture_check_matches(expected, result(1, stderr=diagnostic)))
        for bad in (result(0, stderr=diagnostic), result(2, stderr=diagnostic),
                    result(1, stderr=diagnostic, timed_out=True), result(1, b"extra", diagnostic),
                    result(1, stderr=diagnostic.replace(b":21:", b":20:")),
                    result(1, stderr=b"input.yv:1:21: E0001: expected E0010\n"),
                    result(1, stderr=b"input.yv:1:21: U0001: unknown E0010\n"),
                    result(1, stderr=b"input.yv: E0010: unavailable at 1:21\n")):
            with self.subTest(observed=bad):
                self.assertFalse(bootstrap.fixture_check_matches(expected, bad))
        self.assertFalse(bootstrap.fixture_check_matches({**expected, "diagnostic": "E0011"},
                                                         result(1, stderr=diagnostic)))

    def test_support_boundaries_preserve_the_declared_diagnostic_and_message(self):
        diagnostic = b"input.yv:2:3: U0001: opaque receiver is outside the subset\n"
        for kind in ("unsupported", "shared_unsupported"):
            expected = {"kind": kind, "diagnostic": "U0001", "message": "opaque receiver"}
            self.assertTrue(bootstrap.fixture_check_matches(expected, result(1, stderr=diagnostic)))
            self.assertFalse(bootstrap.fixture_check_matches(expected,
                             result(1, stderr=diagnostic.replace(b"receiver", b"field"))))
            self.assertFalse(bootstrap.fixture_check_matches(expected,
                             result(1, stderr=diagnostic.replace(b"U0001", b"E0001"))))

    def test_acceptance_requires_success_and_clean_frontend_streams(self):
        for kind in ("run", "panic"):
            expected = {"kind": kind}
            self.assertTrue(bootstrap.fixture_check_matches(expected, result(0)))
            for bad in (result(1), result(0, b"unexpected"), result(0, stderr=b"error"),
                        result(0, timed_out=True)):
                with self.subTest(kind=kind, observed=bad):
                    self.assertFalse(bootstrap.fixture_check_matches(expected, bad))

    def test_program_output_is_compared_as_bytes_on_both_streams(self):
        expected = {"kind": "run", "stdout": "甲\0尾\n", "stderr": "消息\n"}
        out = expected["stdout"].encode()
        err = expected["stderr"].encode()
        self.assertTrue(bootstrap.fixture_execution_matches(expected, result(0, out, err)))
        for bad in (result(101, out, err), result(0, out, err, timed_out=True), result(0, out[:-1], err),
                    result(0, out.replace(b"\0", b""), err), result(0, out, err.replace(b"\n", b"\r\n"))):
            with self.subTest(observed=bad):
                self.assertFalse(bootstrap.fixture_execution_matches(expected, bad))
        self.assertFalse(bootstrap.fixture_execution_matches({**expected, "stdout": "甲尾\n"},
                                                              result(0, out, err)))

    def test_panic_requires_the_runtime_exit_and_category(self):
        expected = {"kind": "panic", "stdout": "before\n", "panic": "P-OVERFLOW"}
        out = b"before\n"
        err = b"yavo panic [P-OVERFLOW] at input.yv:3:5: integer overflow\n"
        self.assertTrue(bootstrap.fixture_execution_matches(expected, result(101, out, err)))
        for bad in (result(0, out, err), result(101, out, err, timed_out=True), result(101, b"", err),
                    result(101, out, b"note: " + err), result(101, out, err.replace(b"P-OVERFLOW", b"P-BOUNDS"))):
            with self.subTest(observed=bad):
                self.assertFalse(bootstrap.fixture_execution_matches(expected, bad))

    def test_incomplete_or_malformed_expectations_are_rejected(self):
        for invalid in ({"kind": "run"}, {"kind": "panic", "stdout": ""},
                        {"kind": "reject"}, {"kind": "reject", "diagnostic": "wrong"},
                        {"kind": "shared_unsupported", "diagnostic": "E0010"},
                        {"kind": "unsupported", "diagnostic": "E0001"},
                        {"kind": "reject", "diagnostic": "E0010", "diagnostic_at": [0, 3]},
                        {"kind": "reject", "diagnostic": "E0010", "diagnostic_at": [1, True]}):
            with self.subTest(case=invalid), self.assertRaises(ValueError):
                bootstrap.validate_expectation({"id": "probe", "file": "input.yv", **invalid})


if __name__ == "__main__":
    unittest.main()

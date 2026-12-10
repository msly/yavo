#!/usr/bin/env python3
"""Negative controls for byte replay and the retained target workload contract."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import tempfile
import unittest

import target_retirement as gate
import target_retirement_receipt as reader

RECEIPT = None


class FrozenContract(unittest.TestCase):
    def test_original_workloads_and_comment_oracles(self):
        contract = gate.load_contract()
        self.assertEqual([len(r["files"]) for r in contract["workloads"]], [1, 1, 5, 2, 1])
        self.assertEqual(contract["workloads"][0]["expected_stdout"],
                         "5\n9\n-3 -1 3 1\n7 6 1\n255 0 200\n-128 127\n18446744073709551615\ntrue false true\n")

    def test_complete_release_matrix_and_default_windows_name(self):
        contract = gate.load_contract()
        matrix = [gate.build_argv(Path("qualified-stage2"), r, t)
                  for r in contract["workloads"] for t in contract["targets"]]
        self.assertEqual(len(matrix), 30)
        self.assertTrue(all("--release" in argv for argv, _, _ in matrix))
        defaults = [(argv, name) for argv, name, default in matrix if default]
        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0][1], "run_arith.exe")
        self.assertNotIn("-o", defaults[0][0])

    def test_shared_header_parser_rejection_controls(self):
        self.assertEqual(len(gate.target.header_controls()), 6)


class RawEvidence(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.work = Path(self.temporary.name).resolve()
        self.directory = self.work / "commands" / "example"
        self.directory.mkdir(parents=True)
        (self.directory / "stdout.bin").write_bytes(b"expected\n")
        (self.directory / "stderr.bin").write_bytes(b"")
        self.argv = ["qualified-stage2", "build", "original.yv", "--release", "--target", "x86_64-linux-musl"]
        self.env = {"YAVO_CC": "", "YAVO_NO_CACHE": "1"}
        self.row = {"argv": self.argv.copy(), "cwd": str(self.work), "environment": self.env.copy(),
                    "stdin": {"kind": "devnull"}, "exit_code": 0, "timed_out": False, "launch_error": None,
                    "stdout": gate.support.identity(self.directory / "stdout.bin"),
                    "stderr": gate.support.identity(self.directory / "stderr.bin")}

    def tearDown(self):
        self.temporary.cleanup()

    def check(self):
        gate.support.save(self.directory / "command.json", self.row)
        reader.Evidence(self.work).command("example", self.row, self.argv, self.work, self.env, stdout=b"expected\n")

    def rejected(self):
        with self.assertRaises((ValueError, OSError, KeyError)):
            self.check()

    def test_valid_raw_command(self):
        self.check()

    def test_recomputed_output_hash_cannot_replace_oracle(self):
        (self.directory / "stdout.bin").write_bytes(b"candidate-selected expectation\n")
        self.row["stdout"] = gate.support.identity(self.directory / "stdout.bin")
        self.rejected()

    def test_recomputed_stderr_hash_cannot_hide_diagnostic(self):
        (self.directory / "stderr.bin").write_bytes(b"unexpected warning\n")
        self.row["stderr"] = gate.support.identity(self.directory / "stderr.bin")
        self.rejected()

    def test_missing_raw_stream(self):
        (self.directory / "stdout.bin").unlink()
        self.rejected()

    def test_changed_target(self):
        self.row["argv"][-1] = "aarch64-linux-musl"
        self.rejected()

    def test_missing_release(self):
        self.row["argv"].remove("--release")
        self.rejected()

    def test_changed_backend_environment(self):
        self.row["environment"]["YAVO_CC"] = "cc"
        self.rejected()

    def test_changed_stdin(self):
        self.row["stdin"] = {"kind": "unrecorded-pipe"}
        self.rejected()

    def test_boolean_exit_is_not_success(self):
        self.row["exit_code"] = False
        self.rejected()

    def test_success_code_cannot_hide_timeout(self):
        self.row["timed_out"] = True
        self.rejected()

    def test_success_code_cannot_hide_launch_error(self):
        self.row["launch_error"] = "failed to launch"
        self.rejected()

    def test_changed_working_directory(self):
        self.row["cwd"] = str(self.work.parent)
        self.rejected()

    def test_receipt_cannot_disagree_with_command_log(self):
        self.check()
        self.row["exit_code"] = 1
        with self.assertRaises(ValueError):
            reader.Evidence(self.work).command("example", self.row, self.argv, self.work, self.env, stdout=b"expected\n")


class ActualMatrixEvidence(unittest.TestCase):
    def setUp(self):
        if RECEIPT is None:
            self.skipTest("pass --receipt after actual matrix production for raw-evidence mutation controls")
        self.report = json.loads(RECEIPT.read_bytes())
        self.contract = gate.load_contract()

    def verify(self):
        r = self.report
        return reader.verify_work(r, Path(r["work"]), Path(r["compiler"]["path"]), self.contract,
                                  Path(r["toolchain"]["executable"]["path"]), r["toolchain"]["version"])

    def test_actual_bytes_replay(self):
        self.assertEqual(self.verify()["release_builds"], 30)

    def test_dropped_foreign_workload_build(self):
        self.report["builds"].pop()
        with self.assertRaises(ValueError):
            self.verify()

    def test_duplicate_build_substitution(self):
        self.report["builds"][-1] = copy.deepcopy(self.report["builds"][0])
        with self.assertRaises(ValueError):
            self.verify()

    def test_dropped_host_execution(self):
        next(r for r in self.report["builds"] if "run" in r).pop("run")
        with self.assertRaises((ValueError, KeyError)):
            self.verify()

    def test_wrong_build_mode(self):
        self.report["builds"][0]["mode"] = "debug"
        with self.assertRaises(ValueError):
            self.verify()

    def test_candidate_hash_cannot_replace_binary_header(self):
        self.report["builds"][0]["header"]["machine"] = -1
        with self.assertRaises(ValueError):
            self.verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--receipt", type=Path)
    args, rest = parser.parse_known_args()
    RECEIPT = args.receipt.resolve() if args.receipt else None
    unittest.main(argv=[__file__, *rest])

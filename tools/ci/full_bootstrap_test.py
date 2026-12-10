#!/usr/bin/env python3
"""Protect the public no-Rust Full entry and independent repeated attempts."""
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "selfhost"))
import bootstrap
import full_bootstrap as gate


class ProductFullTests(unittest.TestCase):
    def test_default_full_dispatches_without_a_historical_compiler(self):
        with mock.patch.object(sys, "argv", ["bootstrap.py", "--tier", "full"]), \
                mock.patch.object(gate, "run_product_full", return_value=23) as run:
            self.assertEqual(bootstrap.main(), 23)
        options = run.call_args.args[0]
        self.assertIsNone(options.stage0)
        self.assertFalse(options.live_reference)
        commands = gate.commands(options)
        self.assertEqual([label for label, _ in commands],
                         ["semantics", "semantic-replay", "applications", "application-replay"])
        self.assertTrue(all("--stage0" not in argv and "--live-reference" not in argv
                            for _, argv in commands))

    def test_historical_compiler_requires_an_explicit_paired_flag(self):
        for argv in (["--stage0", "historical/yavo"], ["--live-reference"],
                     ["--tier", "full", "--seed-compiler", "unqualified/yavo"]):
            with self.subTest(argv=argv), mock.patch.object(sys, "argv", ["bootstrap.py", *argv]), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                bootstrap.main()
            self.assertEqual(error.exception.code, 2)

    def test_failed_full_can_be_retried_without_overwriting_attempt_logs(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            options = SimpleNamespace(output=output, zig=None)
            directories = []

            def fail(_argv, logs, *_args, **_kwargs):
                logs.mkdir(parents=True, exist_ok=False)
                directories.append(logs)
                (logs / "stderr.bin").write_text("failure " + str(len(directories)))
                return {"exit_code": 1, "timed_out": False}, b"", b"failed"

            with mock.patch.object(gate.seed, "rust_free_environment", return_value=({}, {})), \
                    mock.patch.object(gate.core_environment, "inspect", return_value={}), \
                    mock.patch.object(gate.support, "execute", side_effect=fail), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(gate.run_product_full(options), 1)
                self.assertEqual(gate.run_product_full(options), 1)
            self.assertEqual(len(directories), 2)
            self.assertNotEqual(directories[0], directories[1])
            self.assertEqual([p.joinpath("stderr.bin").read_text() for p in directories],
                             ["failure 1", "failure 2"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

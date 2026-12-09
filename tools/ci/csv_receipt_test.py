#!/usr/bin/env python3
"""Negative controls for the independent data CLI evidence."""
import io
import json
import tempfile
import tarfile
import unittest
from pathlib import Path
from unittest.mock import patch

import csv_check
import csv_receipt as replay
import csv_support as support
import dep_support


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name).resolve()

    def archive(self, members):
        path = self.work / "fixture-inputs.tar.gz"
        with tarfile.open(path, "w:gz") as stream:
            for name, data in members:
                info = tarfile.TarInfo(name)
                if data is None:
                    info.type = tarfile.DIRTYPE
                    stream.addfile(info)
                else:
                    info.size = len(data)
                    stream.addfile(info, io.BytesIO(data))
        return {"artifact": support.identity(path), "verified": True,
                "original_paths_removed": True, "regular_files": 1}

    def check_archive(self, record):
        replay.verify_fixture_archive(support, self.work, record,
                                      {self.work / "inputs/a": b"original"}, {self.work / "inputs"})

    def test_original_fixture(self):
        self.check_archive(self.archive([("inputs", None), ("inputs/a", b"original")]))

    def test_bad_fixture_archives(self):
        for members in [
            [("inputs", None)],
            [("inputs", None), ("inputs/a", b"changed")],
            [("inputs", None), ("inputs/a", b"original"), ("inputs/a", b"original")],
            [("inputs", None), ("inputs/a", b"original"), ("inputs/extra", None)],
            [("inputs", None), ("inputs/a", b"original"), ("../escape", b"x")],
        ]:
            with self.subTest(members=members), self.assertRaises(ValueError):
                self.check_archive(self.archive(members))

    def test_raw_command_and_stream(self):
        logs = self.work / "command"
        logs.mkdir()
        (logs / "stdout.bin").write_bytes(b"ok")
        (logs / "stderr.bin").write_bytes(b"")
        argv = ["compiler", "build", "src/main.yv"]
        row = {"argv": argv, "cwd": str(self.work), "environment": {"PATH": ""},
               "exit_code": 0, "timed_out": False, "launch_error": None,
               "stdout": support.identity(logs / "stdout.bin"),
               "stderr": support.identity(logs / "stderr.bin")}
        support.save(logs / "command.json", row)
        self.assertEqual(replay.command(support, row, logs, argv, self.work, {"PATH": ""}, 0), (b"ok", b""))
        for change in ({"exit_code": 1}, {"argv": ["other"]}, {"environment": {}}):
            forged = dict(row, **change)
            support.save(logs / "command.json", forged)
            with self.assertRaises(ValueError):
                replay.command(support, forged, logs, argv, self.work, {"PATH": ""}, 0)
        support.save(logs / "command.json", row)
        (logs / "stdout.bin").write_bytes(b"forged")
        with self.assertRaises(ValueError):
            replay.command(support, row, logs, argv, self.work, {"PATH": ""}, 0)

    def test_cache_environment(self):
        for enabled in (True, False):
            path = self.work / str(enabled)
            self.assertEqual(replay.cache_env(path, enabled), support.cache_environment(path, enabled))

    def test_frozen_producer_rejects_core_or_live(self):
        with patch("core_environment.inspect", return_value={}), patch("selfhost_driver.bootstrap_drivers") as driver:
            for receipt in ({"reference_mode": "frozen-fixtures"},
                            {"reference_mode": "live-stage0", "full_fixtures": {}}):
                driver.return_value = ([], receipt)
                with self.assertRaises(ValueError):
                    csv_check.qualified_producers(self.work, {})

    def test_frozen_inventory(self):
        for app, total in [(csv_check, 139), (dep_support.create_native(), 113)]:
            cases, _, _ = app.support.frozen_oracle()
            self.assertEqual(len(app.frozen.stderr_digests(app.APP_SLUG, cases)), total)


if __name__ == "__main__":
    unittest.main()

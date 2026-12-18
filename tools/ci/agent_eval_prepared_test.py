#!/usr/bin/env python3
"""Prepared R6 replay must preserve historical bytes and reject unbound inputs."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agent_eval_prepared as prepared


class PreparedReplayTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "repo"
        self.destination = Path(self.temporary.name) / "replay"
        self.current = "tools/ci/agent_docs.py"
        self.archive = "archive/old.py"
        self.stable = "docs/stable.md"
        self.put(self.current, b"current checker\n")
        self.put(self.archive, b"original checker\n")
        self.put(self.stable, b"original guide\n")
        self.manifest = {"status": "prepared_blocked", "files": {
            self.current: prepared.digest(b"original checker\n"),
            self.stable: prepared.digest(b"original guide\n"),
        }}
        raw = json.dumps(self.manifest).encode()
        self.put(str(prepared.PACKET / "prepared-manifest.json"), raw)
        self.manifest_sha = prepared.digest(raw)
        self.put_config({"provider": {"requested_model": None, "expected_reported_model": None}, "freeze": {"sha256": None}})

    def put(self, name, raw):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def put_config(self, config):
        self.put(str(prepared.PACKET / "EXECUTOR_CONFIG.json"), json.dumps(config).encode())

    def replay(self, **kwargs):
        return prepared.reconstruct(self.root, self.destination, manifest_sha256=self.manifest_sha,
                                    archived_inputs=kwargs.get("archived_inputs", {self.current: self.archive}))

    def test_old_bytes_reconstructed_without_overwriting_current_checker(self):
        report = self.replay()
        self.assertEqual((self.destination / self.current).read_bytes(), b"original checker\n")
        self.assertEqual((self.root / self.current).read_bytes(), b"current checker\n")
        self.assertEqual(report["prepared_files"], 2)
        self.assertEqual(report["inputs"][self.current]["source"], self.archive)

    def test_original_manifest_cannot_be_refrozen(self):
        self.put(str(prepared.PACKET / "prepared-manifest.json"), b"{}\n")
        with self.assertRaisesRegex(ValueError, "original prepared manifest changed"):
            self.replay()

    def test_archive_and_nonarchived_inputs_cannot_change(self):
        for name in (self.archive, self.stable):
            with self.subTest(name=name):
                old = (self.root / name).read_bytes()
                self.put(name, old + b"changed\n")
                with self.assertRaisesRegex(ValueError, "prepared input changed"):
                    self.replay()
                self.put(name, old)

    def test_no_implicit_fallback_to_current_checker(self):
        with self.assertRaisesRegex(ValueError, "prepared input changed"):
            self.replay(archived_inputs={})

    def test_configured_provider_is_refused_before_execution(self):
        self.put_config({"provider": {"requested_model": "configured", "expected_reported_model": None}, "freeze": {"sha256": None}})
        with self.assertRaisesRegex(ValueError, "unconfigured executor"):
            self.replay()

    def test_archive_symlink_is_not_accepted(self):
        (self.root / self.archive).unlink()
        (self.root / self.archive).symlink_to(self.root / self.stable)
        with self.assertRaisesRegex(ValueError, "unsafe prepared input path"):
            self.replay()


class RepositoryPreparedInputsTests(unittest.TestCase):
    def test_frozen_guides_replayed_without_reading_current_guides(self):
        names = ("docs/agent-api-index.md", "docs/agent-start.md")
        read = prepared.input_bytes

        def reject_live_guides(root, name):
            self.assertNotIn(name, names, "R6 must not read a mutable current guide")
            return read(root, name)

        with tempfile.TemporaryDirectory() as directory, patch.object(
            prepared, "input_bytes", side_effect=reject_live_guides
        ):
            dest = Path(directory)
            report = prepared.reconstruct(prepared.ROOT, dest)
            self.assertEqual(report["prepared_files"], 94)
            for name in names:
                with self.subTest(name=name):
                    source = str(prepared.PACKET / "docs/sources" / Path(name).name)
                    self.assertEqual(report["inputs"][name]["source"], source)
                    self.assertEqual((dest / name).read_bytes(), read(prepared.ROOT, source))


if __name__ == "__main__":
    unittest.main()

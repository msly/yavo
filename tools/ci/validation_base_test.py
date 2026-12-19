#!/usr/bin/env python3
"""Real Git controls for event ranges and explicit periodic Full coverage."""
import contextlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import validation_plan as plan


class Baselines(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        changes = contextlib.ExitStack()
        self.addCleanup(changes.close)
        changes.enter_context(patch.object(plan, "ROOT", self.root))
        environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        environment.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        changes.enter_context(patch.dict(os.environ, environment, clear=True))
        self.git("init", "-q")
        self.git("config", "user.name", "Yavo test")
        self.git("config", "user.email", "test@yavo.invalid")
        self.write("selfhost/tests/cases.json", '{"schema":"yavo-selfhost-cases/1","cases":[]}\n')
        self.git("add", ".")
        self.git("commit", "-qm", "fallback")
        self.fallback = self.git("rev-parse", "HEAD")
        self.write("previous", "previous change\n")
        self.git("add", ".")
        self.git("commit", "-qm", "previous")
        self.base = self.git("rev-parse", "HEAD")
        self.write("current", "current change\n")
        self.git("add", ".")
        self.git("commit", "-qm", "current")
        self.policy = {"schema": "yavo-validation-policy/1", "batch": 63,
                       "full_every_batches": 5, "milestone": False,
                       "baseline_commit": self.fallback}

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root,
                                       stderr=subprocess.PIPE, text=True).strip()

    def test_event_range_excludes_previously_merged_work(self):
        baseline = plan.selection_baseline(self.policy, self.base)
        self.assertEqual(baseline, self.base)
        self.assertEqual(self.git("diff", "--name-only", baseline, "HEAD"), "current")
        self.assertEqual(set(self.git("diff", "--name-only", self.fallback, "HEAD").splitlines()),
                         {"previous", "current"})
        result = plan.resolve(self.policy, baseline=baseline)
        self.assertEqual(result["baseline_commit"], self.base)

    def test_absent_or_new_branch_base_uses_checked_in_fallback(self):
        for base in (None, "", "0" * 40):
            with self.subTest(base=base):
                self.assertEqual(plan.selection_baseline(self.policy, base), self.fallback)

    def test_invalid_nonzero_base_fails_instead_of_hiding_changes(self):
        for base in ("missing-ref", "--help", "f" * 40):
            with self.subTest(base=base), self.assertRaises(subprocess.CalledProcessError):
                plan.selection_baseline(self.policy, base)

    def test_unrelated_commit_is_not_an_incremental_base(self):
        tree = self.git("rev-parse", "HEAD^{tree}")
        unrelated = subprocess.check_output(["git", "commit-tree", tree, "-m", "unrelated"],
                                            cwd=self.root, text=True).strip()
        with self.assertRaises(subprocess.CalledProcessError):
            plan.selection_baseline(self.policy, unrelated)

    def test_baseline_without_manifest_is_rejected(self):
        self.git("rm", "selfhost/tests/cases.json")
        self.git("commit", "-qm", "remove manifest")
        with self.assertRaises(subprocess.CalledProcessError):
            plan.selection_baseline(self.policy, "HEAD")

    def test_scheduled_full_cannot_be_downgraded_by_core_request(self):
        for requested in ("auto", "core", "full-fixtures", "full-applications", "full"):
            result = plan.resolve(self.policy, requested, event="schedule")
            self.assertEqual(result["tier"], "full")
            self.assertIn("scheduled Full", result["reasons"])
            self.assertTrue(all(result[key] for key in
                                ("full_fixtures", "full_applications", "full_sanitizers")))
        self.assertEqual(plan.resolve(self.policy, event="pull_request")["tier"], "core")


if __name__ == "__main__":
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Real Git controls for local-only routing, plus frontend failure propagation."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import dev


def policy(**updates):
    return {"schema": "yavo-validation-policy/1", "batch": 63, "full_every_batches": 5,
            "baseline_commit": "HEAD", "milestone": False, **updates}


class Changes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        change = patch.object(dev, "ROOT", self.root)
        change.start()
        self.addCleanup(change.stop)
        env = patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        dev.git("init", "-q")
        dev.git("config", "user.name", "local test")
        dev.git("config", "user.email", "test@example.invalid")
        self.write("tools/ci/selfhost_fix.py")
        self.write("plain")
        self.write("compiler/toolchain.lock")
        dev.git("add", ".")
        dev.git("commit", "-qm", "base")
        self.base = dev.commit("HEAD")

    def write(self, name, content="base"):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")

    def project(self):
        return dev.route(policy(), self.base, "auto", "")

    def test_rename_keeps_deleted_contract_and_both_paths(self):
        dev.git("mv", "tools/ci/selfhost_fix.py", "other.py")
        dev.git("commit", "-qm", "move")
        self.assertEqual(dev.paths_since(self.base), {"other.py", "tools/ci/selfhost_fix.py"})
        tier = self.project()
        self.assertTrue(tier["full_fixtures"] and tier["full_applications"] and tier["full_sanitizers"])

    def test_index_worktree_and_untracked_paths(self):
        self.write("compiler/toolchain.lock", "index only")
        dev.git("add", "compiler/toolchain.lock")
        self.write("compiler/toolchain.lock")
        self.write("plain", "dirty")
        self.write("tools/ci/old retirement example.py")
        self.assertEqual(dev.paths_since(self.base),
                         {"compiler/toolchain.lock", "plain", "tools/ci/old retirement example.py"})
        self.assertTrue(self.project()["p0_sanitizer_qualification"])

    def test_untracked_alone_can_escalate(self):
        self.assertFalse(self.project()["full_fixtures"])
        self.write("tools/ci/another_retirement_check.py")
        self.assertTrue(self.project()["full_sanitizers"])

    def test_unknown_change_never_suppresses_native_and_seed(self):
        self.write("weird.name")
        self.assertTrue(any("Native Core" in s for s in dev.pending(self.project())))
        self.assertIn("Seed x3", dev.pending(self.project()))

    def test_bad_ref_or_diff_is_not_empty(self):
        with self.assertRaises(subprocess.CalledProcessError):
            dev.commit("--help")
        with self.assertRaises(subprocess.CalledProcessError):
            dev.paths_since("missing-base")

    def test_no_core_override_at_milestone(self):
        for batch, mark, ref in ((65, False, ""), (63, True, ""), (63, False, "refs/tags/v1")):
            tier = dev.route(policy(batch=batch, milestone=mark), self.base, "core", ref)
            self.assertIn("Source-free Full x3", dev.pending(tier))
            self.assertIn("P0 sanitizers", dev.pending(tier))

    def test_explicit_base_drives_selection_without_old_history(self):
        self.write("tools/ci/validation-policy.json", json.dumps(policy(baseline_commit="missing-old-history")))
        args = SimpleNamespace(base=self.base, requested="auto", compiler=None, jobs=1)
        report = {"checks": []}
        cases = [{"id": "arithmetic"}]
        with patch.object(dev.bootstrap, "validate_cases", return_value=cases), \
                patch.object(dev.core_cases, "select", return_value=(cases,
                    {"selected_cases": 1, "available_cases": 1})) as select, \
                patch.object(dev, "controls", return_value=iter(())):
            dev.run(args, report)
        self.assertEqual(select.call_args.args, (cases, self.base))
        self.assertEqual(report["plan"]["baseline_commit"], self.base)
        self.assertEqual(select.call_args.kwargs["changed_paths"], set(report["changed"]))


class Controls(unittest.TestCase):
    def test_parallel_overlaps_but_keeps_serial_commands_and_order(self):
        with patch.object(dev.subprocess, "run") as serial:
            expected = list(dev.controls(1))
        self.assertEqual(expected, ["tools/seed/seed.py", "tools/ci/validation_plan_test.py",
                                    "tools/ci/full_routing_test.py", "tools/ci/core_environment_test.py",
                                    "tools/ci/subset_encoding_test.py", "tools/ci/dev_test.py"])
        barrier = threading.Barrier(2, timeout=5)
        with patch.object(dev.subprocess, "run", side_effect=lambda *a, **kw: barrier.wait()) as parallel:
            self.assertEqual(list(dev.controls(2)), expected)
        self.assertCountEqual(parallel.call_args_list, serial.call_args_list)

    def test_later_failure_cannot_hide_earlier_failure(self):
        later = threading.Event()

        def run(command, **kwargs):
            if command[2] == "tools/ci/validation_plan_test.py":
                self.assertTrue(later.wait(5))
                raise subprocess.CalledProcessError(7, command, stderr=b"first failure")
            if command[2] == "tools/ci/full_routing_test.py":
                later.set()
                raise subprocess.TimeoutExpired(command, 45)

        passed = []
        with patch.object(dev.subprocess, "run", side_effect=run), \
                self.assertRaises(subprocess.CalledProcessError) as error:
            passed.extend(dev.controls(2))
        self.assertEqual(passed, ["tools/seed/seed.py"])
        self.assertEqual(error.exception.stderr, b"first failure")

    def test_timeout_still_aborts(self):
        with patch.object(dev.subprocess, "run", side_effect=subprocess.TimeoutExpired("seed", 45)), \
                self.assertRaises(subprocess.TimeoutExpired):
            list(dev.controls(3))


class Feedback(unittest.TestCase):
    def test_clean_selection_matches_ordinary_bootstrap(self):
        cases = [{"id": name, "file": "run/" + name + ".yv"} for name in dev.core_cases.CORE_IDS]
        cases.append({"id": "unrelated", "file": "run/unrelated.yv"})
        prior = json.dumps({"cases": cases}).encode()
        with patch.object(dev.subprocess, "check_output", side_effect=[prior, "", prior]):
            ordinary = dev.core_cases.select(cases, "base")
            self.assertEqual(ordinary, dev.core_cases.select(cases, "base", changed_paths=set()))

    def test_missing_diff_keeps_nonzero_status_and_no_ci_claim(self):
        output = io.StringIO()
        with patch.object(sys, "argv", ["dev", "--json", "--base", "not-a-yavo-ref-000"]), \
                contextlib.redirect_stdout(output):
            self.assertEqual(dev.main(), 1)
        report = json.loads(output.getvalue())
        self.assertIs(report["ci_qualified"], False)
        self.assertNotIn("plan", report)
        self.assertIn("undetermined", report["required_evidence"][0])

    def test_reject_cannot_match_arbitrary_nonzero_exit(self):
        rejected = {"id": "negative", "kind": "reject", "file": "sample.yv", "diagnostic": "E0010"}
        fake = subprocess.CompletedProcess([], 1, b"", b"x:1:1: E0011: other\n")
        with patch.object(dev.subprocess, "run", return_value=fake):
            with self.assertRaisesRegex(ValueError, "negative"):
                dev.frontend(Path(__file__), [rejected], {})

    def test_untracked_module_helper_enlarges_selection(self):
        cases = [{"id": name, "file": "run/" + name + ".yv"} for name in dev.core_cases.CORE_IDS]
        cases.append({"id": "extra", "file": "modules/example/main.yv"})
        prior = json.dumps({"cases": cases}).encode()
        with patch.object(dev.subprocess, "check_output", return_value=prior):
            _, report = dev.core_cases.select(cases, "base", changed_paths={"selfhost/tests/modules/example/new.yv"})
        self.assertIn("changed sibling module or fixture", report["reasons"]["extra"])


if __name__ == "__main__":
    unittest.main()

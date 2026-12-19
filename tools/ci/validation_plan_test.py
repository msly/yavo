#!/usr/bin/env python3
"""Small controls for tier escalation and changed-case selection; no builds."""
import copy
import importlib.util
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plan = load("validation_plan_control", "tools/ci/validation_plan.py")
core = load("core_cases_control", "selfhost/core_cases.py")


class CoreSelectionTests(unittest.TestCase):
    def setUp(self):
        self.prior = [{"id": name, "kind": "run", "file": "run/" + name + ".yv"}
                      for name in core.CORE_IDS]
        self.prior += [
            {"id": "control_changed", "kind": "run", "file": "run/control_changed.yv"},
            {"id": "control_unrelated", "kind": "run", "file": "run/control_unrelated.yv"},
            {"id": "control_module_a", "kind": "run", "file": "modules/alpha/main.yv"},
            {"id": "control_module_b", "kind": "run", "file": "modules/beta/main.yv"},
        ]
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.write("tools/ci/validation-policy.json", '{"baseline_commit": "test-baseline"}')
        for case in self.prior:
            self.write("selfhost/tests/" + case["file"], "fn main() {}\n")
        root = patch.object(core, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def case(self, name, filename, source):
        row = {"id": name, "kind": "run", "file": filename}
        self.prior.append(row)
        self.write("selfhost/tests/" + filename, source)
        return row

    def select(self, current, changed=(), windows=False):
        def git(argv, **kwargs):
            if argv[:2] == ["git", "show"]:
                return json.dumps({"cases": self.prior}).encode()
            if argv[:3] == ["git", "diff", "--name-only"]:
                return "\0".join(changed)
            self.fail("unexpected Git command: " + repr(argv))
        with patch.object(core.subprocess, "check_output", side_effect=git):
            # ROOT was established at import. This makes later platform-dependent
            # Path use behave like Windows while Git still emits POSIX paths.
            with patch.object(core, "Path", PureWindowsPath if windows else Path):
                selected, receipt = core.select(current, "test-baseline")
        return {row["id"] for row in selected}, receipt

    def test_one_run_change_does_not_select_its_whole_directory(self):
        selected, receipt = self.select(self.prior, ["selfhost/tests/run/control_changed.yv"])
        self.assertEqual(selected, set(core.CORE_IDS) | {"control_changed"})
        self.assertEqual(receipt["reasons"]["control_changed"], ["changed fixture"])

    def test_module_helper_uses_git_posix_paths_on_windows(self):
        changed = ["selfhost/tests/modules/alpha/helper.yv"]
        for windows in (False, True):
            with self.subTest(windows=windows):
                selected, receipt = self.select(self.prior, changed, windows=windows)
                self.assertEqual(selected, set(core.CORE_IDS) | {"control_module_a"})
                self.assertIn("changed sibling module or fixture", receipt["reasons"]["control_module_a"])

    def test_helper_outside_modules_selects_its_importer_only(self):
        self.case("control_interface", "interface72/main.yv", "use contract\nfn main() {}\n")
        self.case("control_independent", "interface72/other.yv", "fn main() {}\n")
        helper = "selfhost/tests/interface72/contract.yv"
        self.write(helper, "pub interface Value { fn get(self) -> int }\n")
        for windows in (False, True):
            with self.subTest(windows=windows):
                selected, receipt = self.select(self.prior, [helper], windows=windows)
                self.assertEqual(selected, set(core.CORE_IDS) | {"control_interface"})
                self.assertEqual(receipt["reasons"]["control_interface"], ["changed imported source: " + helper])

    def test_grouped_transitive_and_cyclic_imports_use_the_entry_directory(self):
        row = self.case("control_graph", "graph/main.yv", "use nested/{left,\n right}\nfn main() {}\n")
        self.write("selfhost/tests/graph/nested/left.yv", "use common\n")
        self.write("selfhost/tests/graph/nested/right.yv", "use nested/left\n")
        common = "selfhost/tests/graph/common.yv"
        self.write(common, "use nested/right\n")
        wrong_root = "selfhost/tests/graph/nested/common.yv"
        self.write(wrong_root, "fn unrelated() {}\n")
        selected, _ = self.select(self.prior, [common])
        self.assertEqual(selected, set(core.CORE_IDS) | {row["id"]})
        selected, _ = self.select(self.prior, [wrong_root])
        self.assertEqual(selected, set(core.CORE_IDS))
        self.assertEqual(core.dependencies(row), {
            "selfhost/tests/graph/nested/left.yv", "selfhost/tests/graph/nested/right.yv", common})

    def test_added_and_deleted_imports_are_dependencies_even_when_missing(self):
        row = self.case("control_missing", "feature/main.yv", "use helper\nfn main() {}\n")
        helper = "selfhost/tests/feature/helper.yv"
        for exists in (False, True, False):
            with self.subTest(exists=exists):
                if exists:
                    self.write(helper, "pub fn value() -> int { return 1 }\n")
                else:
                    (self.root / helper).unlink(missing_ok=True)
                selected, _ = self.select(self.prior, [helper])
                self.assertEqual(selected, set(core.CORE_IDS) | {row["id"]})

    def test_standard_changes_reach_indirect_users_without_selecting_unrelated_cases(self):
        row = self.case("control_standard", "feature/main.yv", "use helper\nfn main() {}\n")
        self.write("selfhost/tests/feature/helper.yv", "use std/{strings, path}\n")
        self.write("std/strings.yv", "use std/iter\n")
        self.write("std/iter.yv", "pub struct Cursor {}\n")
        self.write("std/path.yv", "// independent module\n")
        for changed in ("std/iter.yv", "selfhost/std_source.yv", "tools/seed/embed_std.py"):
            with self.subTest(changed=changed):
                selected, _ = self.select(self.prior, [changed])
                self.assertEqual(selected, set(core.CORE_IDS) | {row["id"]})
        selected, _ = self.select(self.prior, ["std/unrelated.yv"])
        self.assertEqual(selected, set(core.CORE_IDS))

    def test_import_scanner_ignores_comments_strings_and_character_literals(self):
        source = '''// use comment
use folder/ // comment
    {left, right}
fn main() { println("use quoted"); println('u') }
'''
        self.assertEqual(core.imported_modules(source), {"folder/left", "folder/right"})

    def test_source_prefix_imports_select_the_assembled_case(self):
        row = self.case("control_prefixed", "feature/main.yv", "fn main() {}\n")
        row["source_prefix"] = "prefix.yv"
        self.write("selfhost/prefix.yv", "use std/strings\n")
        self.write("std/strings.yv", "// source-backed module\n")
        selected, _ = self.select(self.prior, ["std/strings.yv"])
        self.assertEqual(selected, set(core.CORE_IDS) | {row["id"]})

    def test_linked_examples_do_not_have_an_unbound_local_module_graph(self):
        # Bootstrap executes the byte-identical tests/ copy. A local import in
        # examples/ would resolve against a different entry directory and needs
        # its own execution/input contract before it can share that evidence.
        manifest = json.loads((ROOT / "selfhost/tests/cases.json").read_bytes())["cases"]
        for row in manifest:
            if "example" in row:
                with self.subTest(example=row["example"]):
                    source = (ROOT / "selfhost/examples" / row["example"]).read_text(encoding="utf-8")
                    self.assertFalse({key for key in core.imported_modules(source) if not key.startswith("std/")})

    def test_git_diff_includes_canonical_standard_library_and_embedder(self):
        def git(argv, **kwargs):
            if argv[:2] == ["git", "show"]:
                return json.dumps({"cases": self.prior}).encode()
            self.assertEqual(argv, ["git", "diff", "--name-only", "--no-renames", "-z", "test-baseline", "--",
                                    "selfhost", "std", "tools/seed/embed_std.py"])
            return ""
        with patch.object(core.subprocess, "check_output", side_effect=git):
            core.select(self.prior, "test-baseline")

    def git_baseline(self):
        self.write("selfhost/tests/cases.json", json.dumps({"cases": self.prior}))
        subprocess.run(["git", "init", "--quiet"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "add", "."], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "-c", "user.name=Core selector control", "-c",
                        "user.email=core-control@example.invalid", "commit", "--quiet", "-m", "baseline"],
                       cwd=self.root, check=True, capture_output=True)
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()

    def test_git_rename_selects_importers_of_old_and_new_module_paths(self):
        before = self.case("control_before", "feature/main.yv", "use before\nfn main() {}\n")
        after = self.case("control_after", "feature/other.yv", "use after\nfn main() {}\n")
        old = self.write("selfhost/tests/feature/before.yv", "pub fn value() -> int { return 1 }\n")
        baseline = self.git_baseline()
        old.rename(old.with_name("after.yv"))
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True, capture_output=True)
        selected, _ = core.select(self.prior, baseline)
        self.assertEqual({row["id"] for row in selected}, set(core.CORE_IDS) | {before["id"], after["id"]})

    def test_git_unicode_paths_are_not_c_quoted_or_split_as_lines(self):
        # A newline component is valid on POSIX; Windows still exercises Git's
        # default quoting of non-ASCII filenames with the Chinese component.
        component = "目录" + ("\nfixture" if os.name != "nt" else "")
        row = self.case("control_unicode", component + "/main.yv", "use helper\nfn main() {}\n")
        helper = self.write("selfhost/tests/" + component + "/helper.yv", "pub struct Value { x: int }\n")
        baseline = self.git_baseline()
        helper.write_text("pub struct Value { x: int, y: int }\n", encoding="utf-8")
        selected, _ = core.select(self.prior, baseline)
        self.assertEqual({case["id"] for case in selected}, set(core.CORE_IDS) | {row["id"]})

    def test_core_snapshot_binds_helpers_outside_modules_and_detects_added_paths(self):
        boot = load("core_snapshot_control", "selfhost/bootstrap.py")
        row = self.case("control_snapshot", "methods61/mod_basic/main.yv", "use nested/helper\nfn main() {}\n")
        helper = self.write("selfhost/tests/methods61/mod_basic/nested/helper.yv", "pub struct Point {}\n")
        standard = self.write("std/strings.yv", "// standard source\n")
        generator = self.write("tools/seed/embed_std.py", "# generator\n")
        with patch.object(boot, "ROOT", self.root), patch.object(boot, "SELFHOST", self.root / "selfhost"):
            before = boot.fixture_modules([row], "core")
            self.assertIn(helper, before)
            self.assertNotIn(self.root / "selfhost/tests" / row["file"], before)
            added = self.write("selfhost/tests/methods61/mod_basic/added.yv", "")
            self.assertEqual(boot.fixture_modules([row], "core") - before, {added})
            self.assertEqual(boot.standard_library_sources(), {standard, generator})

    def test_new_or_changed_manifest_entries_are_always_selected(self):
        current = copy.deepcopy(self.prior)
        current.append({"id": "control_new", "kind": "run", "file": "run/new.yv"})
        next(row for row in current if row["id"] == "control_unrelated")["stdout"] = "changed expectation\n"
        selected, receipt = self.select(current)
        self.assertEqual(selected, set(core.CORE_IDS) | {"control_new", "control_unrelated"})
        self.assertEqual(receipt["reasons"]["control_new"], ["new or changed expectation"])

    def test_changed_prefix_or_example_selects_dependent_case(self):
        row = next(row for row in self.prior if row["id"] == "control_unrelated")
        row.update(source_prefix="model.yv", example="owned_token_store.yv")
        for changed in ("selfhost/model.yv", "selfhost/examples/owned_token_store.yv"):
            with self.subTest(changed=changed):
                selected, _ = self.select(self.prior, [changed])
                self.assertEqual(selected, set(core.CORE_IDS) | {"control_unrelated"})

    def test_missing_semantic_spine_case_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "core cases disappeared"):
            self.select(self.prior[1:])


class TierTests(unittest.TestCase):
    def policy(self, **changes):
        return {"schema": "yavo-validation-policy/1", "batch": 52, "full_every_batches": 5,
                "milestone": False, "baseline_commit": "test-baseline", **changes}

    def test_complete_semantics_only_on_request_gate_changes_or_full(self):
        for request, changed, milestone, tier, complete in (
                ("auto", False, False, "core", False),
                ("core", True, False, "core", True),
                ("full-fixtures", False, False, "core", True),
                ("full-fixtures", False, True, "full", True),
                ("full", False, False, "full", True)):
            with self.subTest(request=request, change=changed, milestone=milestone):
                result = plan.resolve(self.policy(milestone=milestone), request, fixture_changes=changed)
                self.assertEqual((result["tier"], result["full_fixtures"]), (tier, complete))

    def test_frozen_applications_require_full_fixtures(self):
        for requested, touched, milestone, expected in (
                ("auto", False, False, (False, False)),
                ("auto", True, False, (True, True)),
                ("full-fixtures", False, False, (True, False)),
                ("full-applications", False, False, (True, True)),
                ("core", False, True, (True, True))):
            with self.subTest(requested=requested, touched=touched, milestone=milestone):
                result = plan.resolve(self.policy(milestone=milestone), requested, application_changes=touched)
                self.assertEqual((result["full_fixtures"], result["full_applications"]), expected)

    def test_cadence_milestone_and_release_cannot_be_downgraded(self):
        scenarios = [(self.policy(batch=55), "", "batch cadence"),
                     (self.policy(milestone=True), "", "declared milestone"),
                     (self.policy(), "refs/tags/v0.1.0", "release tag")]
        for policy, ref, reason in scenarios:
            for requested in ("auto", "core", "full"):
                with self.subTest(policy=policy, ref=ref, requested=requested):
                    result = plan.resolve(policy, requested, ref)
                    self.assertEqual(result["tier"], "full")
                    self.assertIn(reason, result["reasons"])

    def test_ordinary_batch_is_core_and_manual_full_escalates(self):
        for requested in ("auto", "core"):
            self.assertEqual(plan.resolve(self.policy(), requested, "refs/heads/main")["tier"], "core")
        self.assertEqual(plan.resolve(self.policy(), "full")["tier"], "full")

    def test_qualifications_are_explicit_single_batch_without_full_escalation(self):
        options = {"p0_sanitizer_qualification_batch": 54, "performance_qualification_batch": 54}
        for batch, tier, qualified in ((54, "core", True), (55, "full", False), (56, "core", False)):
            result = plan.resolve(self.policy(batch=batch, **options), "core", "refs/heads/main")
            self.assertEqual(result["tier"], tier)
            self.assertEqual(result["p0_sanitizer_qualification"], qualified)
            self.assertEqual(result["paired_performance"], qualified)
        ordinary = plan.resolve(self.policy(batch=54))
        self.assertFalse(ordinary["p0_sanitizer_qualification"])
        self.assertFalse(ordinary["paired_performance"])

    def test_p0_gate_change_qualifies_independent_job_without_full_escalation(self):
        result = plan.resolve(self.policy(), p0_changes=True)
        self.assertEqual(result["tier"], "core")
        self.assertTrue(result["p0_sanitizer_qualification"])
        self.assertFalse(result["full_fixtures"])
        self.assertFalse(plan.resolve(self.policy())["p0_sanitizer_qualification"])

    def test_invalid_cadence_and_boolean_policy_are_rejected(self):
        for changes in ({"batch": True}, {"full_every_batches": 0}, {"milestone": "false"},
                        {"p0_sanitizer_qualification_batch": True}, {"performance_qualification_batch": 0}):
            with self.assertRaises(ValueError):
                plan.resolve(self.policy(**changes))


if __name__ == "__main__":
    unittest.main(verbosity=2)

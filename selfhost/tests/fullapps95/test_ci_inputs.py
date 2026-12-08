"""Keep the CI change selector in step with the frozen inputs the application runner reads."""
import ast
from fnmatch import fnmatchcase
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/ci"))
import full_applications
import validation_plan


class CIInputTests(unittest.TestCase):
    def test_git_selector_includes_every_bound_repository_file(self):
        bound = {Path(name).relative_to(ROOT).as_posix() for name in full_applications.application_inputs()}
        tracked = subprocess.check_output(
            ["git", "ls-files", "-z", "--", *validation_plan.APPLICATION_GATE], cwd=ROOT)
        selected = set(tracked.decode("utf-8").split("\0"))
        self.assertFalse(bound - selected, sorted(bound - selected))

    def test_push_and_pull_request_include_bound_markdown(self):
        bound = {Path(name).relative_to(ROOT).as_posix() for name in full_applications.application_inputs()
                 if name.endswith(".md")}
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        for event, end in (("push", "pull_request"), ("pull_request", "workflow_dispatch")):
            section = workflow.split(f"\n  {event}:\n", 1)[1].split(f"\n  {end}:\n", 1)[0]
            rules = [ast.literal_eval(line.strip()[2:]) for line in section.split("    paths:\n", 1)[1].splitlines()
                     if line.strip().startswith("- ")]
            # All frozen specs are nested paths. The workflow uses ordered includes and exclusions.
            for name in bound:
                matches = [rule for rule in rules if fnmatchcase(name, rule.removeprefix("!"))]
                with self.subTest(event=event, file=name):
                    self.assertTrue(matches and not matches[-1].startswith("!"))


if __name__ == "__main__":
    unittest.main()

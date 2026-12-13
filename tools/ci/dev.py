#!/usr/bin/env python3
"""Offline development feedback only. Never starts, waits for, or qualifies CI."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
import validation_plan as plan

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "selfhost"))
import bootstrap
import core_cases

CONTROLS = (("tools/seed/seed.py", "check"), ("tools/ci/validation_plan_test.py",),
            ("tools/ci/full_routing_test.py",), ("tools/ci/core_environment_test.py",),
            ("tools/ci/subset_encoding_test.py",), ("tools/ci/dev_test.py",))


def controls(jobs):
    # Independent read-only scripts with isolated scratch directories. Consume
    # results in declaration order so failures retain the same successful prefix.
    def check(command):
        subprocess.run([sys.executable, "-B", *command], cwd=ROOT, capture_output=True,
                       timeout=45, check=True)
        return command[0]

    if jobs == 1:
        yield from map(check, CONTROLS)
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            yield from pool.map(check, CONTROLS)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.PIPE)


def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip().decode("ascii")


def paths_since(base, patterns=()):
    # Keep both sides of renames and the index even if an edit was undone
    # only in the working tree. Use CI's own Git pathspecs, not Python globs.
    paths = set()
    for args in (("diff", "--name-only", "--no-renames", base, "HEAD"),
                 ("diff", "--name-only", "--no-renames", "--cached", base),
                 ("diff", "--name-only", "--no-renames", base),
                 ("ls-files", "--others", "--exclude-standard")):
        names = git(*args, "-z", "--", *patterns)
        paths.update(os.fsdecode(p) for p in names.split(b"\0") if p)
    return paths


def route(policy, base, requested, ref):
    changes = [bool(paths_since(base, spec)) for spec in
               (plan.FIXTURE_GATE, plan.APPLICATION_GATE, plan.P0_GATE, plan.SANITIZER_GATE)]
    return plan.resolve(policy, requested, ref, *changes)


def pending(tier):
    items = ["Native Core x3 (including verify/fix)"]
    full = tier["tier"] == "full"
    items.append("Source-free Full x3" if full else "Seed x3")
    for field in ("full_fixtures", "full_applications", "full_sanitizers", "paired_performance"):
        if tier[field]:
            items.append(field)
    if full or tier["p0_sanitizer_qualification"]:
        items.append("P0 sanitizers")
    return items


def frontend(compiler, cases, result):
    # Reuse the real check oracle; do not execute or claim runtime results.
    result.update(status="running", matches_worktree="not verified", compiler_sha256=bootstrap.digest(compiler), passed=0)
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            source = bootstrap.SELFHOST / "tests" / case["file"]
            if "source_prefix" in case:
                assembled = Path(tmp) / "input.yv"
                assembled.write_bytes(bootstrap.prefix_path(case).read_bytes() + source.read_bytes())
                source = assembled
            proc = subprocess.run([compiler, "check", source], cwd=ROOT, timeout=15, capture_output=True)
            actual = {"record": {"timed_out": False, "exit_code": proc.returncode},
                      "stdout": proc.stdout, "stderr": proc.stderr}
            if not bootstrap.fixture_check_matches(case, actual):
                raise ValueError("unexpected frontend result: " + case["id"])
            result["passed"] += 1
    if bootstrap.digest(compiler) != result["compiler_sha256"]:
        raise ValueError("compiler changed during preflight")
    result["status"] = "passed"


def run(args, report):
    policy = json.loads((ROOT / "tools/ci/validation-policy.json").read_bytes())
    baseline = commit(policy["baseline_commit"])
    base = commit(args.base) if args.base else baseline
    changed = paths_since(base)
    tier = route(policy, base, args.requested, os.getenv("GITHUB_REF", ""))
    report.update(base=base, head=commit("HEAD"), changed=sorted(changed),
                  plan=tier, required_evidence=pending(tier))
    for cached in ([], ["--cached"]):
        git("diff", "--check", *cached, base, "--")
    for name in sorted(changed):
        source = ROOT / name
        if name.endswith(".py") and source.is_file():
            if not source.resolve().is_relative_to(ROOT):
                raise ValueError("Python input outside checkout: " + name)
            compile(source.read_bytes(), name, "exec")
    # Match the policy baseline for semantic selection even with a custom
    # push base. Include untracked module helpers before the first git add.
    fixtures = changed if base == baseline else changed | paths_since(baseline, ("selfhost",))
    cases, selected = core_cases.select(bootstrap.validate_cases(), baseline, changed_paths=fixtures)
    report["selection"] = {key: selected[key] for key in ("selected_cases", "available_cases")}
    report["selection"]["additional"] = [c["id"] for c in cases if c["id"] not in core_cases.CORE_IDS]
    for name in controls(args.jobs):
        report["checks"].append(name)
    if args.compiler:
        frontend(args.compiler.resolve(), cases, report["frontend"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="Git commit to compare against (default: policy baseline)")
    parser.add_argument("--compiler", type=Path, help="also check selected fixtures with this trusted binary")
    parser.add_argument("--jobs", type=int, choices=(1, 2, 3),
                        default=min(3, os.cpu_count() or 1) if sys.platform == "linux" else 1,
                        help="parallel control scripts (Linux: up to 3, elsewhere: 1; 1 runs serially)")
    parser.add_argument("--requested", default="auto",
                        choices=("auto", "core", "full-fixtures", "full-applications", "full"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    started = time.monotonic()
    report = {"scope": "development-only", "ci_qualified": False, "checks": [],
              "frontend": {"status": "not run"}, "required_evidence": ["undetermined; do not skip CI"]}
    try:
        run(args, report)
    except (OSError, ValueError, KeyError, TypeError, SyntaxError, RuntimeError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
        if isinstance(error, subprocess.CalledProcessError):
            report["detail"] = ((error.stdout or b"") + (error.stderr or b""))[-1500:].decode("utf-8", "replace")
    report["seconds"] = round(time.monotonic() - started, 3)
    report["status"] = "failed" if "error" in report else "preflight_passed"
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print(f"Development only: {report['status']} ({report['seconds']}s); not CI evidence.")
        if "plan" in report:
            print(f"{len(report['changed'])} changed paths; projected tier: {report['plan']['tier']}")
        if "selection" in report:
            print("Selected frontend cases:", report["selection"]["selected_cases"],
                  "|", report["frontend"]["status"])
        if args.compiler:
            print("Existing binary only; its correspondence to this checkout was not verified.")
        if "error" in report:
            print(report["error"], report.get("detail", ""), file=sys.stderr)
        print("Still required:", ", ".join(report["required_evidence"]))
    return int("error" in report)


if __name__ == "__main__":
    sys.exit(main())

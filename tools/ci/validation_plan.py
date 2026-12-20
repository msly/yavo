#!/usr/bin/env python3
"""Resolve incremental Core selection and the independent Full requirements."""
import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


RETIREMENT_GATE = ("tools/ci/*retirement*.py", "tools/ci/p0_native*", "tools/ci/rust-archive.json",
                   "selfhost/tests/runtime104", "selfhost/tests/targets104", "selfhost/tests/execution104",
                   "selfhost/tests/filesystem104", "selfhost/tests/modulelinks104", "tools/ci/selfhost_modulelinks.py",
                   "tools/ci/modules104", "tools/ci/module_originals.py", "tools/ci/module_originals_test.py",
                   "tools/ci/spec104", "selfhost/full_bootstrap.py", "tools/ci/full_bootstrap_test.py", "tools/ci/semantic104",
                   "tools/ci/allocations104.json", "tools/ci/selfhost_allocations.py", "tools/ci/selfhost_fix.py",
                   "tools/ci/selfhost_verify.py", "tools/ci/execution104_cache.json", "tools/ci/p0_alloc_control.c",
                   "tools/ci/p0_native_backend.c", "tools/sanitizers/oracle", "tools/ci/rust-retirement-coverage.json",
                   "tools/ci/execution_controls.py", "tools/ci/internal_unit_receipt*.py",
                   "tools/ci/selfhost_fix_snapshot*.py", "tools/ci/rust-retirement-originals",
                   "tools/ci/runtime104_windows_path.json", "tools/ci/cache_longpath.py",
                   "tools/ci/producer_equivalence*.py")

FIXTURE_GATE = (*RETIREMENT_GATE, ".github/workflows/ci.yml", "tools/ci/full_routing_test.py", "selfhost/bootstrap.py", "selfhost/core_cases.py", "selfhost/tests/fullfixtures94",
                "tools/ci/full_fixture_receipt.py", "tools/ci/selfhost_driver.py",
                "tools/ci/core_environment.py", "tools/ci/validation_plan.py", "tools/ci/validation_base_test.py",
                "tools/ci/selfhost_digest.py", "selfhost/digest.yv", "selfhost/tests/digest50_test.yv",
                "selfhost/tests/digest50", "selfhost/tests/fulldigest97",
                "compiler/runtime/yavo_rt.h", "compiler/toolchain.lock", "tools/ci/csv_support.py",
                "tools/ci/windows_support.py", "tools/ci/windows_support_test.py", "tools/ci/csv_sanitize.py",
                "tools/ci/selfhost_errors.py", "tools/ci/selfhost_errors_receipt.py",
                "tools/ci/selfhost_errors_test.py", "selfhost/tests/errors51", "selfhost/tests/errors55",
                "selfhost/tests/fullerrors98", "examples/test-summary/tests",
                "tools/ci/test_summary_receipt.py", "tools/ci/package_test_summary.py")
APPLICATION_GATE = (*FIXTURE_GATE, "selfhost/*application*.py", "selfhost/tests/applications",
                    "selfhost/tests/fullapps95", "selfhost/tests/fullsummary96", "tools/ci/*application*.py",
                    "tools/ci/test_summary.py", "tools/ci/test_summary_receipt.py", "tools/ci/package_test_summary.py",
                    "tools/ci/csv*.py", "tools/ci/dep*.py", "tools/ci/selfhost_cache.py", "selfhost/driver.yv", "selfhost/tests/p0sanitize99", "selfhost/tests/driver49/native_probe.c", "tools/ci/windows_support.py",
                    "examples/test-summary", "examples/csv-check", "examples/dep-index",
                    "compiler/runtime/yavo_rt.h", "compiler/toolchain.lock", "docs/stdlib_contract.md",
                    "experiments/coldstart-2026-11-21-r4/TASKS.md",
                    "experiments/coldstart-2026-11-21-r4/tasks/T11*",
                    "experiments/coldstart-2026-11-21-r4/yavo/T11.yv",
                    "experiments/coldstart-2026-11-21-r4/evidence",
                    "experiments/coldstart-2026-11-22-r5/runs/yavo-b/tasks/T01/final",
                    "experiments/coldstart-2026-11-22-r5/runs/yavo-b/tasks/T04/final",
                    "experiments/coldstart-2026-11-22-r5/runs/yavo-b/tasks/T11/final",
                    "experiments/coldstart-2026-11-22-r5/judge/cases.json",
                    "experiments/coldstart-2026-11-22-r5/TASKS.md",
                    "experiments/coldstart-2026-11-22-r5/public")


# P0 remains a separate Linux job, enabled on Full or an explicit qualification,
# and on changes to its contract/exporter/runner rather than every language batch.
P0_GATE = ("tools/sanitizers", "compiler/tests/p0",
           "compiler/runtime", "compiler/toolchain.lock", "tools/seed/seed.py")


# Independent full sanitizer evidence is mandatory at Full and when its own
# execution/replay contracts or runtime change; ordinary unrelated Core stays light.
SANITIZER_GATE = (*RETIREMENT_GATE, "tools/ci/full_routing_test.py", "tools/ci/system_sanitize.py", "tools/ci/system_sanitize_receipt.py",
                  "tools/ci/system_runtime_probe.c", "tools/ci/selfhost_sanitize.py",
                  "tools/ci/selfhost_sanitize_receipt.py", "tools/ci/selfhost_compiler_sanitize.py",
                  "tools/ci/sanitizer_migration_test.py", "tools/sanitizers/run.py",
                  "compiler/runtime", "compiler/toolchain.lock")


def gate_changed(base, paths):
    if not base:
        return False
    if base == "0" * 40:
        return True
    changed = subprocess.check_output(["git", "diff", "--name-only", "--no-renames", base, "HEAD", "--", *paths], cwd=ROOT)
    return bool(changed)


def selection_baseline(policy, diff_base=None):
    """Use the event's complete change range, not a growing historical batch.

    A missing/zero event base (manual run, schedule or new branch) uses the
    checked-in fallback. A malformed, missing or unrelated nonzero base is an
    error: it must never turn a changed-input gate into an empty diff.
    """
    ref = diff_base if diff_base and diff_base != "0" * 40 else policy["baseline_commit"]
    resolved = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"],
        cwd=ROOT, stderr=subprocess.PIPE, text=True, encoding="ascii").strip()
    subprocess.run(["git", "merge-base", "--is-ancestor", resolved, "HEAD"],
                   cwd=ROOT, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    subprocess.run(["git", "cat-file", "-e", resolved + ":selfhost/tests/cases.json"],
                   cwd=ROOT, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return resolved


def resolve(policy, requested="auto", ref="", fixture_changes=False, application_changes=False, p0_changes=False, sanitizer_changes=False,
            *, baseline=None, event=""):
    if policy.get("schema") != "yavo-validation-policy/1":
        raise ValueError("unknown validation policy")
    batch, every = policy["batch"], policy["full_every_batches"]
    if type(batch) is not int or batch < 1 or type(every) is not int or every < 1:
        raise ValueError("batch and cadence must be positive integers")
    if type(policy["milestone"]) is not bool:
        raise ValueError("milestone must be boolean")
    if requested not in ("auto", "core", "full-fixtures", "full-applications", "full"):
        raise ValueError("unknown tier")
    reasons = []
    if batch % every == 0:
        reasons.append("batch cadence")
    if policy["milestone"]:
        reasons.append("declared milestone")
    if ref.startswith("refs/tags/"):
        reasons.append("release tag")
    if event == "schedule":
        reasons.append("scheduled Full")
    if requested == "full":
        reasons.append("manual full request")
    full_apps = bool(reasons) or requested == "full-applications" or application_changes
    full_sanitizers = bool(reasons) or sanitizer_changes
    result = {"tier": "full" if reasons else "core", "batch": batch,
              "baseline_commit": baseline or policy["baseline_commit"],
              "reasons": reasons or ["ordinary batch"],
              "full_fixtures": full_apps or requested == "full-fixtures" or fixture_changes or full_sanitizers,
              "full_applications": full_apps, "full_sanitizers": full_sanitizers}
    for field, output in (("p0_sanitizer_qualification_batch", "p0_sanitizer_qualification"),
                          ("performance_qualification_batch", "paired_performance")):
        qualification = policy.get(field)
        if qualification is not None and (type(qualification) is not int or qualification < 1):
            raise ValueError("qualification batch must be a positive integer")
        result[output] = qualification == batch
    result["p0_sanitizer_qualification"] |= bool(p0_changes)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requested", default="auto", choices=("auto", "core", "full-fixtures", "full-applications", "full"))
    args = parser.parse_args()
    policy = json.loads((ROOT / "tools/ci/validation-policy.json").read_bytes())
    base = os.environ.get("CI_DIFF_BASE")
    baseline = selection_baseline(policy, base)
    result = resolve(policy, args.requested, os.environ.get("GITHUB_REF", ""),
                     gate_changed(base, FIXTURE_GATE), gate_changed(base, APPLICATION_GATE),
                     gate_changed(base, P0_GATE), gate_changed(base, SANITIZER_GATE),
                     baseline=baseline, event=os.environ.get("GITHUB_EVENT_NAME", ""))
    print(json.dumps(result, ensure_ascii=False))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write("tier=" + result["tier"] + "\n")
            out.write("baseline=" + result["baseline_commit"] + "\n")
            for name in ("full_fixtures", "full_applications", "full_sanitizers", "p0_sanitizer_qualification", "paired_performance"):
                out.write(name + "=" + str(result[name]).lower() + "\n")


if __name__ == "__main__":
    main()

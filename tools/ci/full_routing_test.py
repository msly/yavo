#!/usr/bin/env python3
"""Guard Core/Full routing, Rust isolation, required gates and raw evidence.

Only the indentation/scalar forms used by ci.yml are accepted. Conditions use a
small AST interpreter: unknown expressions fail closed, without a YAML package.
"""
import ast
import copy
import fnmatch
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
CLI = ("driver", "diagnostics", "driverjson", "driveremit", "buildemit",
       "buildtarget", "runtarget", "cliinfo", "process", "verify", "fix", "allocations")
PACKAGED = CLI[:9]
CALLBACK_GATE = "experiments/abstractions-2026-12-14/a1/check.py"
OBSERVERS = ("options56_while_let_owned_sources_and_exits", "patterns53_drop_before_body")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(lines, indent):
    result, key, multiline = {}, None, False
    for line in lines:
        match = re.match(r"^ {" + str(indent) + r"}([A-Za-z_][\w-]*):(?: *(.*))?$", line)
        if match:
            key, value = match.groups()
            value = value or ""
            multiline = value in ("|", "|-", ">", ">-")
            result[key] = "" if multiline else value
        elif multiline and line.startswith(" " * (indent + 2)):
            result[key] += line[indent + 2:] + "\n"
    return result


def parse_workflow(text):
    lines = text.splitlines()
    require("jobs:" in lines, "workflow jobs mapping is missing")
    begin = lines.index("jobs:")
    starts = [(i, match.group(1)) for i, line in enumerate(lines)
              if i > begin and (match := re.fullmatch(r"  ([\w-]+):", line))]
    require(starts, "workflow jobs mapping is empty")
    jobs = {}
    for at, (start, name) in enumerate(starts):
        end = starts[at + 1][0] if at + 1 < len(starts) else len(lines)
        block = lines[start + 1:end]
        positions = [i for i, line in enumerate(block) if re.match(r"^      - (?:name|uses|id):", line)]
        steps = []
        for k, first in enumerate(positions):
            last = positions[k + 1] if k + 1 < len(positions) else len(block)
            raw = block[first:last]
            step = fields(["        " + raw[0][8:], *raw[1:]], 8)
            step["options"] = fields(raw[1:], 10)
            step["artifact_paths"] = step["options"].get("path", "")
            steps.append(step)
        jobs[name] = {"fields": fields(block[:positions[0]] if positions else block, 4),
                      "steps": steps, "raw": "\n".join(block)}
    return {"global": "\n".join(lines[:begin]), "jobs": jobs}


def expression(source, context):
    source = source.strip()
    if source.startswith("${{") and source.endswith("}}"):
        source = source[3:-2].strip()
    source = source.replace("&&", " and ").replace("||", " or ")
    source = re.sub(r"!(?!=)", " not ", source).strip()
    tree = ast.parse(source, mode="eval")

    def visit(node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = ast.unparse(node)
            if name in ("true", "false"):
                return name == "true"
            require(name in context, "unknown workflow condition value: " + name)
            return context[name]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.args and not node.keywords:
            require(node.func.id in ("always", "success", "failure", "cancelled"),
                    "unknown workflow condition function")
            return node.func.id in ("always", "success")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not visit(node.operand)
        if isinstance(node, ast.BoolOp):
            value = visit(node.values[0])
            for child in node.values[1:]:
                if isinstance(node.op, ast.And) and not value or isinstance(node.op, ast.Or) and value:
                    return value
                value = visit(child)
            return value
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, right = visit(node.left), visit(node.comparators[0])
            if isinstance(node.ops[0], ast.Eq):
                return left == right
            if isinstance(node.ops[0], ast.NotEq):
                return left != right
        raise ValueError("unsupported workflow condition: " + source)

    return visit(tree.body)


def render(source, context):
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: str(expression(m.group(1), context)), source)


def scenario(tier, host):
    runner = {"Linux": "ubuntu-24.04", "Windows": "windows-2025", "macOS": "macos-15"}[host]
    values = {"needs.plan.outputs.tier": tier, "runner.os": host, "matrix.runner": runner,
              "matrix.python": "python" if host == "Windows" else "python3",
              "matrix.suite": "full" if host == "Linux" else "native",
              "matrix.stage0": "yavo.exe" if host == "Windows" else "yavo",
              "needs.plan.outputs.baseline": "frozen-baseline"}
    for key in ("full_fixtures", "full_applications", "full_sanitizers"):
        values["needs.plan.outputs." + key] = "true" if tier == "full" else "false"
    values["needs.plan.outputs.p0_sanitizer_qualification"] = "false"
    values["needs.plan.outputs.paired_performance"] = "false"
    return values


def enabled(job, context):
    if not expression(job["fields"].get("if", "true"), context):
        return []
    return [dict(step, run=render(step.get("run", ""), context))
            for step in job["steps"] if expression(step.get("if", "true"), context)]


def matching(steps, *parts):
    return [(i, step) for i, step in enumerate(steps)
            if all(part in step.get("run", "") for part in parts)]


def one(steps, *parts):
    found = matching(steps, *parts)
    require(len(found) == 1, "expected exactly one active gate: " + " ".join(parts))
    return found[0][0]


def script(name):
    return "tools/ci/" + name + ".py"


def artifact_contains(job, path, context):
    for step in job["steps"]:
        if "actions/upload-artifact@" not in step.get("uses", ""):
            continue
        if not expression(step.get("if", "true"), context):
            continue
        positive, negative = [], []
        for pattern in step.get("artifact_paths", "").splitlines():
            if pattern.startswith("!"):
                negative.append(pattern[1:])
            elif pattern:
                positive.append(pattern)
        def matches(pattern):
            return fnmatch.fnmatchcase(path, pattern) or path.startswith(pattern.rstrip("/") + "/")
        if any(matches(p) for p in positive) and not any(matches(p) for p in negative):
            return True
    return False


def isolation(steps, bootstrap_tier):
    for step in steps:
        command = step["run"]
        require(not re.search(r"(?:^|[\s;&|])(?:cargo|rustc|rustup)(?:\s|$)", command),
                "Rust command leaked into a production job")
        require(not re.search(r"tools/ci/run\.py\s+(?:setup|native|sanitize)\b", command),
                "Rust runner leaked into a production job")
        require("--stage0" not in command and "target_reference_inputs.py" not in command,
                "live reference leaked into a production job")
        require("--live-reference" not in command, "historical reference leaked into a production job")
    bootstrap = one(steps, "selfhost/bootstrap.py", "--tier " + bootstrap_tier)
    prepare = one(steps, script("core_environment"), " prepare")
    before = one(steps, script("core_environment"), " before", "--require-no-stage0-source")
    after = one(steps, script("core_environment"), " after", "--require-no-stage0-source")
    require(prepare < before < bootstrap < after, "production isolation/attestation order changed")
    require(one(steps, script("retirement_contract"), "--check-source-tree") < before,
            "production job does not check physical Rust source retirement")
    return after


def cli_gates(steps, after):
    for name in CLI:
        require(one(steps, script("selfhost_" + name), "--bootstrap-output compiler/target/ci/selfhost") < after,
                "CLI evidence is produced after environment attestation: " + name)


def audit_manual(workflow):
    global_text = workflow["global"]
    require("  workflow_dispatch:" in global_text and not re.search(r"^  (?:push|pull_request|schedule|workflow_call|workflow_run):", global_text, re.M),
            "Rust reference is not manual-only")
    require("rust-reference" in workflow["jobs"], "manual historical Rust reference missing")
    job = workflow["jobs"]["rust-reference"]
    require("ref: 82ed3252026e240abb584697727308b5bb95c954" in job["raw"] and "path: historical" in job["raw"],
            "manual reference source is not immutable and separate")
    for host in ("Linux", "Windows", "macOS"):
        context = scenario("full", host)
        steps = enabled(job, context)
        setup = one(steps, script("run"), " setup")
        native = one(steps, script("run"), " native", "--suite " + context["matrix.suite"])
        require(setup < native and steps[setup].get("working-directory") == "historical"
                and steps[native].get("working-directory") == "historical", "historical Cargo source directory")
        one(steps, script("rust_archive"), "--historical-root historical")
        one(steps, script("target_reference_inputs"))
        one(steps, "cargo test", "--test subset_features")
        one(steps, "selfhost/bootstrap.py", "--tier full", "--live-reference", "--stage0 historical/")
        one(steps, script("subset_core"), "--bootstrap-output compiler/target/ci/rust-differential")
        require(int(job["fields"]["timeout-minutes"]) >= 240, "manual Full budget below 240 minutes")
        for path in ("historical/compiler/target/ci/results.json", "compiler/target/ci/rust-reference-provenance.json",
                     "compiler/target/ci/rust-differential/run-evidence/programs/example/stage2.c"):
            require(artifact_contains(job, path, context), "manual reference raw evidence missing: " + path)
    return True


def audit_zig_runtime(workflow):
    """Keep the optional native runtime away from the clean-cache qualification lanes."""
    action = "./.github/actions/zig-runtime"
    keys = ("ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR")
    for name, job in workflow["jobs"].items():
        if name != "native":
            require(action not in job["raw"] and not any(k in job["raw"] for k in keys),
                    "native Zig cache escaped to " + name)
    require(not any(k in workflow["global"] for k in keys), "global Zig override")
    job = workflow["jobs"]["native"]
    require(job["raw"].count(keys[0] + ":") == 5 and keys[1] not in job["raw"], "unexpected Zig cache scope")
    directory = ("${{ steps.zig_runtime.outputs.directory || env.ZIG_GLOBAL_CACHE_DIR || "
                 "format('{0}/yavo-zig-cold', runner.temp) }}")
    for host in ("Linux", "Windows", "macOS"):
        steps = enabled(job, scenario("core", host))
        for tier in ("full-fixtures", "full-applications", "full"):
            active = enabled(job, scenario(tier, host))
            require([item for item in active if item.get("uses") == action] ==
                    [item for item in steps if item.get("uses") == action], "tier-specific Zig runtime override")
        uses = [i for i, step in enumerate(steps) if step.get("uses") == action]
        consumers = {one(steps, "selfhost/bootstrap.py", "--tier core"),
                     one(steps, script("agent_docs")),
                     one(steps, CALLBACK_GATE),
                     one(steps, script("selfhost_metrics")),
                     one(steps, script("selfhost_patterns"))}
        observed = {i: item["options"][keys[0]] for i, item in enumerate(steps) if keys[0] in item["options"]}
        require(observed == {i: directory for i in consumers}, "unexpected Zig cache consumers")
        if host == "Windows":
            require(not uses, "Windows must not restore or publish cross-run Zig caches")
            continue
        require(len(uses) == 1, "missing verified runtime action")
        pos = uses[0]
        step = steps[pos]
        require(step.get("id") == "zig_runtime" and step["options"].get("platform") == "${{ matrix.runner }}"
                and step["options"].get("publish") == "${{ github.event_name == 'push' && github.ref == 'refs/heads/main' }}",
                "runtime publication must be main-push only")
        require(one(steps, "tools/seed/seed.py install-zig") < pos < min(consumers),
                "native Zig runtime must be selected after installation and before project builds")


def audit(workflow, manual=None):
    jobs = workflow["jobs"]
    require("  schedule:" in workflow["global"] and "cron: '17 20 * * 0'" in workflow["global"],
            "independent weekly Full schedule missing")
    require({"seed", "native", "sanitizers"} <= jobs.keys(), "required CI jobs missing")
    require("rust-reference" not in jobs and "paired-performance" not in jobs,
            "historical Rust job returned to automatic CI")
    for job in jobs.values():
        require(not re.search(r"(?:^|[\s;&|])(?:cargo|rustc|rustup)(?:\s|$)", job["raw"]),
                "automatic job invokes Rust")
    if manual is None:
        manual = parse_workflow((ROOT / ".github/workflows/rust-reference.yml").read_text(encoding="utf-8"))
    audit_manual(manual)

    require(not re.search(r"^\s*(?:RUSTUP_TOOLCHAIN|RUST_BACKTRACE|CARGO_TERM_COLOR):", workflow["global"], re.M),
            "Rust configuration remains workflow-global")
    for tier in ("core", "full"):
        for host in ("Linux", "Windows", "macOS"):
            context = scenario(tier, host)
            native = enabled(jobs["native"], context)
            require(native, "same-commit Native Core is not scheduled")
            after = isolation(native, "core")
            cli_gates(native, after)
            callback = one(native, CALLBACK_GATE, "--bootstrap-output compiler/target/ci/selfhost")
            require(one(native, "selfhost/bootstrap.py", "--tier core") < callback < after,
                    "callback gate must qualify both Core producers before attestation")
            require(("--sanitize-cc gcc" in native[callback]["run"]) == (host == "Linux"),
                    "callback GCC sanitizer must run on Linux only")
            one(native, script("subset_core"), "--bootstrap-output")
            diagnostics = native[one(native, script("selfhost_diagnostics"))]["run"]
            require("--allow-core" in diagnostics, "Native Core diagnostics lost explicit Core qualification")
            require("--core-baseline " + context["needs.plan.outputs.baseline"] in diagnostics,
                    "Core diagnostics lost the event baseline")
            for name in ("verify", "fix"):
                command = native[one(native, script("selfhost_" + name))]["run"]
                require("--coalesce-identical-producers" in command,
                        "Core lost explicit identical-producer reuse: " + name)
                root = "compiler/target/ci/selfhost-" + name + "/"
                require(not artifact_contains(jobs["native"], root + "stage2/probe/empty-caches/global/o/object.o", context),
                        "rebuildable Zig cache leaked into native artifacts: " + name)
                for path in ("receipt.json", "stage2/probe/build/command.json", "stage2/probe/build/stdout.bin",
                             "stage2/probe/program.c", "stage2/probe/program.exe"):
                    require(artifact_contains(jobs["native"], root + path, context),
                            "native CLI raw evidence lost: " + name + "/" + path)
            require(("--core-alongside-full" in diagnostics) == (tier == "full"),
                    "supplemental Core qualification escaped its Full-only scope")
            seed = enabled(jobs["seed"], context)
            one(seed, "tools/seed/seed.py build", "--require-current", "--with-apps")
            if tier == "core":
                continue
            after = isolation(seed, "full-fixtures")
            one(seed, script("execution_controls"))
            longpath = one(seed, script("cache_longpath"), "--compiler build/seed/yavo", "--output build/cache-longpath")
            require(one(seed, "tools/seed/seed.py build") < longpath <
                    one(seed, "selfhost/bootstrap.py --tier full-fixtures"),
                    "long-path memo regression must precede expensive Full")
            require(artifact_contains(jobs["seed"], "build/cache-longpath/receipt.json", context)
                    and artifact_contains(jobs["seed"], "build/cache-longpath/evidence/commands/path-vectors-run/stdout.bin", context),
                    "long-path memo evidence not archived")
            require(artifact_contains(jobs["seed"], "compiler/target/ci/execution-controls/attempt-failed/stderr.bin", context),
                    "native executor failure output is not archived")
            if host == "Windows":
                one(seed, script("windows_support_test"))
            else:
                require(not matching(seed, script("windows_support_test")), "Windows-only control is scheduled on " + host)
            cli_gates(seed, after)
            for name in ("verify", "fix"):
                command = seed[one(seed, script("selfhost_" + name))]["run"]
                require("--coalesce-identical-producers" not in command,
                        "Core producer reuse escaped to Full: " + name)
            internal_reader = one(seed, script("internal_unit_receipt"))
            require(after < internal_reader, "internal predicate replay must bind the completed environment")
            native_uploads = [i for i, step in enumerate(seed) if "actions/upload-artifact@" in step.get("uses", "")
                              and "compiler/target/ci/" in step.get("artifact_paths", "").splitlines()]
            require(len(native_uploads) == 1 and internal_reader < native_uploads[0],
                    "internal predicate replay must precede the complete native archive")
            require(artifact_contains(jobs["seed"], "compiler/target/ci/internal-units-verification.json", context),
                    "internal predicate proof is not archived")
            full = ("full_fixture_receipt", "agent_docs", "subset_core", "selfhost_metrics",
                    "selfhost_digest", "selfhost_errors", "selfhost_errors_receipt",
                    "full_applications", "full_application_receipt", "selfhost_cache",
                    "test_summary", "test_summary_receipt", "csv_check", "dep_check")
            for name in full:
                require(one(seed, script(name)) < after, "Full gate follows attestation: " + name)
            require(one(seed, script("csv_receipt"), "--application csv-check", "--application dep-index") < after,
                    "data CLI archive verification follows attestation")
            original_steps = matching(seed, script("selfhost_patterns"), "--originals")
            require(all(index < after for index, _ in original_steps),
                    "original-source execution follows attestation")
            originals = [s["run"] for _, s in original_steps]
            require(len(originals) == 5, "Full lost an original-source group")
            require(sum("--manifest" not in command for command in originals) == 1,
                    "Full lost default pattern originals")
            for manifest in ("tuples55/originals.json", "options56/originals.json",
                             "references57/originals.json", "references57/borrow-originals.json"):
                require(sum(manifest in command for command in originals) == 1,
                        "Full lost original-source manifest: " + manifest)
            for case in OBSERVERS:
                require(one(seed, script("selfhost_patterns"), "--case " + case) < after,
                        "destruction observation occurs after attestation")
            for name in PACKAGED:
                slug = "selfhost-" + name
                require(one(seed, script("package_test_summary"), "--input compiler/target/ci/" + slug,
                            "--output compiler/target/ci/" + slug + ".tar.gz") < after,
                        "Full CLI packaging follows attestation: " + name)
                require(artifact_contains(jobs["seed"], "compiler/target/ci/" + slug + ".tar.gz", context),
                        "Full CLI package not archived: " + name)
            for name in ("verify", "fix", "allocations"):
                require(artifact_contains(jobs["seed"], "compiler/target/ci/selfhost-" + name + "/run-example/commands/check.json", context),
                        "Full raw CLI evidence not archived: " + name)
            for slug in ("spec-retirement", "semantic-retirement", "runtime-retirement", "target-retirement", "execution-retirement", "filesystem-retirement", "p0-native"):
                module = slug.replace("-", "_")
                producer = one(seed, script(module), "--bootstrap-output compiler/target/ci/selfhost")
                package = one(seed, script("package_test_summary"), "--prefix " + slug)
                reader = one(seed, script(module + "_receipt"), "--archive compiler/target/ci/" + slug + ".tar.gz")
                require(producer < package < reader < after, "retirement producer/package/replay order: " + slug)
                require("always()" in seed[package].get("if", ""), "failed retirement raw evidence is not packaged: " + slug)
                require(artifact_contains(jobs["seed"], "compiler/target/ci/" + slug + ".tar.gz", context),
                        "retirement raw archive missing: " + slug)
                require("--retirement-evidence " + slug in seed[after]["run"], "retirement proof not bound: " + slug)
            module_steps = matching(seed, script("selfhost_modulelinks"), "--bootstrap-output")
            require(len(module_steps) == 2, "module-link producer and reader missing")
            producers = [i for i, step in module_steps if "--verify" not in step["run"]]
            readers = [i for i, step in module_steps if "--verify" in step["run"]]
            require(len(producers) == len(readers) == 1 and producers[0] < one(seed, script("package_test_summary"), "--prefix selfhost-modulelinks") < readers[0] < after,
                    "module-link source/package/replay order")
            require("always()" in seed[one(seed, script("package_test_summary"), "--prefix selfhost-modulelinks")].get("if", ""),
                    "failed module-link raw evidence is not packaged")
            require("--retirement-evidence selfhost-modulelinks" in seed[after]["run"]
                    and artifact_contains(jobs["seed"], "compiler/target/ci/selfhost-modulelinks.tar.gz", context),
                    "module-link archive or attestation missing")
            attestation = seed[after]["run"]
            for flag in ("--tier full-fixtures", "--application-output", "--cache-output",
                         "--test-summary-output", "--test-summary-archive", "--digest-output",
                         "--errors-output", "--errors-archive", "--data-cli csv-check", "--data-cli dep-index"):
                require(flag in attestation, "Full attestation lost required binding: " + flag)
            if host == "Linux":
                for name in ("system_sanitize", "selfhost_sanitize", "system_sanitize_receipt", "selfhost_sanitize_receipt"):
                    require(one(seed, script(name)) < after, "Linux sanitizer gate follows attestation")
                for slug in ("system-sanitize", "selfhost-sanitizers"):
                    require("--sanitizer-evidence " + slug in attestation, "Linux sanitizer evidence is not bound")
                one(enabled(jobs["sanitizers"], context), "tools/sanitizers/selfhost_p0.py")
    audit_zig_runtime(workflow)
    return True


class FullRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = parse_workflow((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))

    def test_zig_runtime_stays_out_of_full_and_only_publishes_on_main(self):
        changed = copy.deepcopy(self.workflow)
        changed["jobs"]["seed"]["raw"] += "\n          ZIG_GLOBAL_CACHE_DIR: /tmp/shared"
        with self.assertRaisesRegex(ValueError, "escaped"):
            audit_zig_runtime(changed)
        changed = copy.deepcopy(self.workflow)
        step = next(item for item in changed["jobs"]["native"]["steps"] if item.get("id") == "zig_runtime")
        step["options"]["publish"] = "true"
        with self.assertRaisesRegex(ValueError, "main-push"):
            audit_zig_runtime(changed)

    def test_windows_must_keep_cold_zig_directory(self):
        changed = copy.deepcopy(self.workflow)
        step = next(item for item in changed["jobs"]["native"]["steps"] if item.get("id") == "zig_runtime")
        step.pop("if")
        with self.assertRaisesRegex(ValueError, "Windows must not restore"):
            audit_zig_runtime(changed)
        self.broken("native", "selfhost/bootstrap.py",
                    lambda step, _: step["options"].update(ZIG_GLOBAL_CACHE_DIR="${{ steps.zig_runtime.outputs.directory }}"),
                    "unexpected Zig cache consumers")

    def test_zig_runtime_rejects_late_save_and_widened_scope(self):
        changed = copy.deepcopy(self.workflow)
        steps = changed["jobs"]["native"]["steps"]
        step = next(item for item in steps if item.get("id") == "zig_runtime")
        steps.remove(step)
        steps.append(step)
        with self.assertRaisesRegex(ValueError, "before project"):
            audit_zig_runtime(changed)
        self.broken("native", "tools/ci/selfhost_driver.py",
                    lambda step, _: step["options"].update(ZIG_GLOBAL_CACHE_DIR="${{ steps.zig_runtime.outputs.directory }}"),
                    "unexpected Zig cache consumers")

    def test_windows_only_controls_cannot_run_on_posix_or_disappear(self):
        for condition in ("needs.plan.outputs.full_fixtures == 'true'", "false"):
            changed = copy.deepcopy(self.workflow)
            step = next(row for row in changed["jobs"]["seed"]["steps"]
                        if script("windows_support_test") in row.get("run", ""))
            step["if"] = condition
            with self.assertRaises(ValueError):
                audit(changed)

    def test_callback_gate_cannot_be_skipped_or_lose_its_linux_sanitizer(self):
        self.broken("native", CALLBACK_GATE, lambda step, _: step.update({"if": "false"}),
                    "expected exactly one active gate")
        self.broken("native", CALLBACK_GATE,
                    lambda step, _: step.update(run=step["run"].split("${{ runner.os")[0]),
                    "callback GCC sanitizer must run on Linux only")

    def test_production_and_reference_keep_complete_separate_coverage(self):
        self.assertTrue(audit(self.workflow))

    def test_weekly_full_cannot_disappear(self):
        changed = copy.deepcopy(self.workflow)
        changed["global"] = changed["global"].replace("  schedule:", "  removed_schedule:")
        with self.assertRaisesRegex(ValueError, "weekly Full"):
            audit(changed)

    def test_core_diagnostics_must_use_the_planned_baseline(self):
        self.broken("native", script("selfhost_diagnostics"),
                    lambda step, _: step.update(run=step["run"].replace(
                        "--core-baseline ${{ needs.plan.outputs.baseline }}", "--core-baseline old-batch")),
                    "event baseline")

    def test_producer_reuse_is_explicit_and_cannot_qualify_full(self):
        for name in ("verify", "fix"):
            self.broken("native", script("selfhost_" + name),
                        lambda step, _: step.update(run=step["run"].replace(" --coalesce-identical-producers", "")),
                        "explicit identical-producer")
            self.broken("seed", script("selfhost_" + name),
                        lambda step, _: step.update(run=step["run"] + " --coalesce-identical-producers"),
                        "escaped to Full")

    def test_native_upload_omits_only_rebuildable_suite_caches(self):
        for name in ("verify", "fix"):
            changed = copy.deepcopy(self.workflow)
            for step in changed["jobs"]["native"]["steps"]:
                if "actions/upload-artifact@" in step.get("uses", ""):
                    step["artifact_paths"] = step["artifact_paths"].replace(
                        "!compiler/target/ci/selfhost-" + name + "/**/empty-caches/**", "")
            with self.assertRaisesRegex(ValueError, "Zig cache leaked"):
                audit(changed)
            changed = copy.deepcopy(self.workflow)
            for step in changed["jobs"]["native"]["steps"]:
                if "actions/upload-artifact@" in step.get("uses", ""):
                    step["artifact_paths"] += "\n!compiler/target/ci/selfhost-" + name + "/**\n"
            with self.assertRaisesRegex(ValueError, "raw evidence lost"):
                audit(changed)

    def broken(self, job, needle, update, message):
        candidate = copy.deepcopy(self.workflow)
        steps = candidate["jobs"][job]["steps"]
        found = [step for step in steps if needle in step.get("run", "")]
        self.assertTrue(found, "negative control cannot find " + needle)
        update(found[0], steps)
        with self.assertRaisesRegex(ValueError, message):
            audit(candidate)

    def test_production_rejects_a_rust_setup_step(self):
        self.broken("seed", "tools/seed/seed.py build",
                    lambda step, _: step.update(run=step["run"] + "\ncargo build --release"),
                    "Rust command")

    def test_same_commit_core_cannot_be_disabled_at_full(self):
        candidate = copy.deepcopy(self.workflow)
        candidate["jobs"]["native"]["fields"]["if"] = "needs.plan.outputs.tier == 'core'"
        with self.assertRaisesRegex(ValueError, "same-commit"):
            audit(candidate)

    def test_supplemental_core_flag_cannot_replace_ordinary_core_contract(self):
        self.broken("native", script("selfhost_diagnostics"),
                    lambda step, _: step.update(run=step["run"] + " --core-alongside-full"),
                    "supplemental Core")

    def test_full_cli_and_sanitizer_cannot_be_silently_skipped(self):
        for needle in (script("selfhost_fix"), script("system_sanitize")):
            with self.subTest(gate=needle):
                self.broken("seed", needle, lambda step, _: step.update({"if": "false"}),
                            "expected exactly one active gate")

    def test_originals_and_destructor_observers_cannot_be_dropped(self):
        for needle, message in (("references57/borrow-originals.json", "original-source"),
                                ("--case patterns53_drop_before_body", "expected exactly one")):
            with self.subTest(gate=needle):
                self.broken("seed", needle, lambda step, _: step.update({"if": "false"}), message)

    def test_attestation_must_follow_every_cli_gate(self):
        def move(step, steps):
            steps.remove(step)
            steps.append(step)
        self.broken("seed", script("selfhost_fix"), move, "after environment attestation")

    def test_manual_reference_keeps_full_cargo_and_raw_evidence(self):
        original = parse_workflow((ROOT / ".github/workflows/rust-reference.yml").read_text())
        candidate = copy.deepcopy(original)
        for step in candidate["jobs"]["rust-reference"]["steps"]:
            if script("run") + " native" in step.get("run", ""):
                step["if"] = "false"
        with self.assertRaisesRegex(ValueError, "expected exactly one"):
            audit(self.workflow, candidate)
        candidate = copy.deepcopy(original)
        for step in candidate["jobs"]["rust-reference"]["steps"]:
            if "artifact_paths" in step:
                step["artifact_paths"] = "compiler/target/ci/*.json"
        with self.assertRaisesRegex(ValueError, "raw evidence"):
            audit(self.workflow, candidate)
        candidate = copy.deepcopy(original)
        candidate["global"] += "\n  push:\n"
        with self.assertRaisesRegex(ValueError, "manual-only"):
            audit(self.workflow, candidate)

    def test_long_path_gate_cannot_be_skipped_or_run_after_full(self):
        self.broken("seed", script("cache_longpath"),
                    lambda step, _: step.update({"if": "false"}), "expected exactly one")
        def move(step, steps):
            steps.remove(step)
            at = next(i for i, row in enumerate(steps) if "selfhost/bootstrap.py --tier full-fixtures" in row.get("run", ""))
            steps.insert(at + 1, step)
        self.broken("seed", script("cache_longpath"), move, "long-path memo regression must precede")

    def test_retirement_gates_cannot_be_skipped_or_unbound(self):
        for slug in ("spec-retirement", "semantic-retirement", "runtime-retirement", "target-retirement", "execution-retirement", "filesystem-retirement", "p0-native"):
            with self.subTest(gate=slug):
                self.broken("seed", script(slug.replace("-", "_") + "_receipt"),
                            lambda step, _: step.update({"if": "false"}), "expected exactly one")
        self.broken("seed", script("core_environment") + " after",
                    lambda step, _: step.update(run=step["run"].replace("--retirement-evidence p0-native", "--wrong-evidence p0-native")),
                    "retirement proof not bound")

    def test_internal_predicate_reader_cannot_be_skipped_early_or_unarchived(self):
        self.broken("seed", script("internal_unit_receipt"),
                    lambda step, _: step.update({"if": "false"}), "expected exactly one")
        def move_before_after(step, steps):
            steps.remove(step)
            at = next(i for i, row in enumerate(steps) if script("core_environment") + " after" in row.get("run", ""))
            steps.insert(at, step)
        self.broken("seed", script("internal_unit_receipt"), move_before_after, "bind the completed environment")
        changed = copy.deepcopy(self.workflow)
        for step in changed["jobs"]["seed"]["steps"]:
            if "actions/upload-artifact@" in step.get("uses", ""):
                step["artifact_paths"] += "\n!compiler/target/ci/internal-units-verification.json\n"
        with self.assertRaisesRegex(ValueError, "proof is not archived"):
            audit(changed)

    def test_expression_reader_fails_closed(self):
        with self.assertRaises(ValueError):
            expression("contains(github.ref, 'main')", {})
        self.assertEqual(expression("true && 'full-fixtures' || 'core'", {}), "full-fixtures")
        self.assertFalse(expression("runner.os != 'Linux' && always()", scenario("full", "Linux")))


if __name__ == "__main__":
    unittest.main(verbosity=2)

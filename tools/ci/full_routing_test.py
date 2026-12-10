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
            step["artifact_paths"] = fields(raw[1:], 10).get("path", "")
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
        require(not re.search(r"bootstrap\.py[^\n]*--tier\s+full(?:\s|$)", command),
                "implicit live Full leaked into a production job")
    bootstrap = one(steps, "selfhost/bootstrap.py", "--tier " + bootstrap_tier)
    prepare = one(steps, script("core_environment"), " prepare")
    before = one(steps, script("core_environment"), " before", "--require-no-stage0-source")
    after = one(steps, script("core_environment"), " after", "--require-no-stage0-source")
    require(prepare < before < bootstrap < after, "production isolation/attestation order changed")
    require(any("sparse-checkout" in s["run"] and "!/compiler/src/" in s["run"] for s in steps[:before]),
            "production checkout no longer omits Rust sources")
    return after


def cli_gates(steps, after):
    for name in CLI:
        require(one(steps, script("selfhost_" + name), "--bootstrap-output compiler/target/ci/selfhost") < after,
                "CLI evidence is produced after environment attestation: " + name)


def audit(workflow):
    jobs = workflow["jobs"]
    require({"seed", "native", "rust-reference", "sanitizers"} <= jobs.keys(), "required CI jobs missing")
    require(not re.search(r"^\s*(?:RUSTUP_TOOLCHAIN|RUST_BACKTRACE|CARGO_TERM_COLOR):", workflow["global"], re.M),
            "Rust configuration remains workflow-global")
    for tier in ("core", "full"):
        for host in ("Linux", "Windows", "macOS"):
            context = scenario(tier, host)
            native = enabled(jobs["native"], context)
            require(native, "same-commit Native Core is not scheduled")
            after = isolation(native, "core")
            cli_gates(native, after)
            one(native, script("subset_core"), "--bootstrap-output")
            diagnostics = native[one(native, script("selfhost_diagnostics"))]["run"]
            require("--allow-core" in diagnostics, "Native Core diagnostics lost explicit Core qualification")
            require(("--core-alongside-full" in diagnostics) == (tier == "full"),
                    "supplemental Core qualification escaped its Full-only scope")
            seed = enabled(jobs["seed"], context)
            one(seed, "tools/seed/seed.py build", "--require-current", "--with-apps")
            reference = enabled(jobs["rust-reference"], context)
            require(reference, "Rust reference coverage was dropped")
            one(reference, script("run"), " setup")
            one(reference, script("target_reference_inputs"))
            one(reference, script("subset_core"), "--bootstrap-output")
            bootstrap = one(reference, "selfhost/bootstrap.py", "--tier " + tier, "--stage0")
            require(bootstrap > one(reference, script("run"), " setup"), "reference builds after use")
            if tier == "core":
                for suite in ("subset_features", "borrow_provenance", "mutref_returns",
                              "index_assignment", "generic_instances"):
                    one(reference, "cargo test", "--test " + suite)
                continue
            one(reference, script("run"), " native", "--suite " + context["matrix.suite"])
            one(reference, "cargo test", "--test subset_features")
            if host == "Linux":
                require(any(script("agent_docs") in s["run"] and "--bootstrap-output" not in s["run"]
                            for s in reference), "Full lost the live starter-guide comparison")
            timeout = render(jobs["rust-reference"]["fields"].get("timeout-minutes", ""), context)
            require(timeout.isdigit() and int(timeout) >= 240, "reference Full budget is below 240 minutes")
            for name in ("results.json", "target-reference-inputs.json",
                         "selfhost/run-evidence/commands/example.json", "selfhost/run-evidence/programs/case/stage2.c"):
                require(artifact_contains(jobs["rust-reference"], "compiler/target/ci/" + name, context),
                        "reference Full raw evidence is not archived: " + name)
            after = isolation(seed, "full-fixtures")
            cli_gates(seed, after)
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
    return True


class FullRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = parse_workflow((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))

    def test_production_and_reference_keep_complete_separate_coverage(self):
        self.assertTrue(audit(self.workflow))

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

    def test_reference_full_keeps_full_cargo_and_raw_evidence(self):
        self.broken("rust-reference", script("run") + " native",
                    lambda step, _: step.update({"if": "false"}), "expected exactly one")
        candidate = copy.deepcopy(self.workflow)
        for step in candidate["jobs"]["rust-reference"]["steps"]:
            if "artifact_paths" in step:
                step["artifact_paths"] = "compiler/target/ci/selfhost/*.json"
        with self.assertRaisesRegex(ValueError, "raw evidence"):
            audit(candidate)
        for step in candidate["jobs"]["rust-reference"]["steps"]:
            if "actions/upload-artifact@" in step.get("uses", ""):
                step.update({"if": "needs.plan.outputs.tier == 'core'",
                             "artifact_paths": "compiler/target/ci/"})
        with self.assertRaisesRegex(ValueError, "raw evidence"):
            audit(candidate)

    def test_expression_reader_fails_closed(self):
        with self.assertRaises(ValueError):
            expression("contains(github.ref, 'main')", {})
        self.assertEqual(expression("true && 'full-fixtures' || 'core'", {}), "full-fixtures")
        self.assertFalse(expression("runner.os != 'Linux' && always()", scenario("full", "Linux")))


if __name__ == "__main__":
    unittest.main(verbosity=2)

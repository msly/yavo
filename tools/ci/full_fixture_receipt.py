#!/usr/bin/env python3
"""Replay a full-fixtures receipt against its manifest, raw command logs and products."""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SELFHOST = ROOT / "selfhost"
spec = importlib.util.spec_from_file_location("full_fixtures_bootstrap", SELFHOST / "bootstrap.py")
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)
SENTINEL = b"existing output must survive a rejected input\n"


def require(condition, detail):
    if not condition:
        raise ValueError("full-fixtures evidence: " + detail)


def command(work, label, record, argv, *, cwd=ROOT, frontend=False, delta=None):
    directory = work / "commands" / label
    require(record == json.loads((directory / "command.json").read_bytes()), label + " command log")
    require(record["argv"] == list(map(str, argv)) and record["cwd"] == str(cwd), label + " invocation")
    require(record["timed_out"] is False and type(record["exit_code"]) is int, label + " completion")
    require(record.get("fixture_environment") == delta, label + " fixture environment")
    env = record["environment"]
    require(env["YAVO_ALLOC_CHECK"] == env["YAVO_NO_CACHE"] == "1"
            and (not frontend or env["PATH"] == ""), label + " compiler environment")
    require(delta is None or "PATH" not in delta or env["PATH"] == delta["PATH"], label + " PATH")
    result = {"record": record}
    for stream in ("stdout", "stderr"):
        data = (directory / stream).read_bytes()
        require(record[stream] == bootstrap.bytes_record(data), label + " " + stream)
        result[stream] = data
    return result


def verify_case(case, row, work, stages, zig, source):
    name = case["id"]
    directory = work / "programs" / name
    require(all(row[key] == case[key] for key in ("id", "file", "kind"))
            and row["passed"] is True and "reference_check" not in row, name + " identity")
    require(bootstrap.digest(source) == row["source_sha256"], name + " source")
    first = command(work, name + "-subset-check", row["subset_check"], [stages[0], "check", source], frontend=True)
    second = command(work, name + "-stage2-check", row["stage2_check"], [stages[1], "check", source], frontend=True)
    require(bootstrap.fixture_check_matches(case, first) and bootstrap.fixture_check_matches(case, second)
            and first["stdout"] == second["stdout"] and first["stderr"] == second["stderr"], name + " stage checks")
    if case["kind"] not in ("run", "panic"):
        require(row["observed_diagnostics"] == bootstrap.codes(first), name + " diagnostic codes")
        for compiler, prefix, evidence in ((stages[0], "", row), (stages[1], "stage2-", row["stage2_rejection"])):
            absent = directory / (prefix + "rejected-new.c")
            existing = directory / (prefix + "rejected.c")
            for state, path in (("new", absent), ("existing", existing)):
                result = command(work, f"{name}-{prefix}reject-{state}", evidence["emit_rejected_" + state],
                                 [compiler, "emit-c", source, "-o", path], frontend=True)
                require(bootstrap.fixture_check_matches(case, result), f"{name} {prefix}reject-{state}")
            require(evidence["no_output_created"] is True and not absent.exists() and not absent.is_symlink()
                    and evidence["existing_output_preserved"] is True and existing.is_file()
                    and not existing.is_symlink() and existing.read_bytes() == SENTINEL,
                    f"{name} {prefix}rejected output guards")
        return

    emitted = directory / "program.c"
    require(row["deterministic_c"] is True, name + " C determinism")
    for key, label, producer, filename, sha_key in (
            ("emit", "-emit", stages[0], "program.c", "generated_c_sha256"),
            ("emit_repeat", "-emit-repeat", stages[0], "repeat.c", "repeat_c_sha256"),
            ("stage2_emit", "-stage2-emit", stages[1], "stage2.c", "stage2_c_sha256")):
        target = directory / filename
        result = command(work, name + label, row[key], [producer, "emit-c", source, "-o", target], frontend=True)
        require(bootstrap.succeeded(result) and bootstrap.digest(target) == row[sha_key] == row["generated_c_sha256"],
                name + label + " generated C")
    require([m["mode"] for m in row["modes"]] == ["debug", "release"], name + " build modes")
    for evidence in row["modes"]:
        mode = evidence["mode"]
        label = f"{name}-{mode}-candidate"
        exe = directory / ("candidate-" + mode + bootstrap.EXE)
        require(evidence["passed"] is True and not any(k.startswith("reference_") for k in evidence),
                label + " candidate producer")
        built = command(work, label + "-build", evidence["candidate_build"],
                        [zig, "cc", *bootstrap.CC_FLAGS[mode], "-I", ROOT / "compiler/runtime", emitted, "-o", exe])
        require(bootstrap.succeeded(built) and bootstrap.digest(exe) == evidence["candidate_sha256"], label + " binary")
        cwd = directory / ("candidate-" + mode + "-cwd") if case.get("isolated_cwd") else ROOT
        ran = command(work, label + "-run", evidence["candidate_run"], [exe], cwd=cwd, delta=case.get("environment"))
        require(bootstrap.fixture_execution_matches(case, ran), label + " execution")


def verify_inventory(receipt, cases):
    names = [case["id"] for case in cases]
    require(len(names) == len(set(names)) and [row["id"] for row in receipt["cases"]] == names,
            "complete current manifest order and IDs")
    require(receipt["total"] == receipt["passed"] == len(cases) and receipt["failed"] == 0
            and receipt["case_counts"] == dict(Counter(case["kind"] for case in cases)), "inventory totals")


def verify_bootstrap(receipt, work, stages, zig):
    checks = {c["id"]: c for c in receipt["checks"]}
    required = {"embedded_runtime_freshness", "locked_zig", "seed_compiler", "build_yavo_frontend",
                "self_compilation_fixed_point", "stage3_binary_reproduces_stage2", "lexer_units", "lexer_units_selfhost",
                "input_output_guard", "existing_output_guard", "dot_alias_output_guard", "hardlink_output_guard",
                "symlink_output_guard", "inputs_unchanged_during_run"}
    require(set(checks) == required and len(checks) == len(receipt["checks"]), "bootstrap auxiliary inventory")
    skipped = {k for k, v in checks.items() if v["passed"] is not True}
    require(not skipped or (bootstrap.EXE == ".exe" and skipped == {"symlink_output_guard"}
                            and checks["symlink_output_guard"]["passed"] is None
                            and checks["symlink_output_guard"]["status"] == "skipped"), "bootstrap checks")
    require(receipt["checks_passed"] == len(required) - len(skipped) and receipt["checks_skipped"] == len(skipped)
            and receipt["checks_failed"] == 0, "bootstrap auxiliary totals")
    seed_exe = work / "seed" / ("yavo-selfhost" + bootstrap.EXE)
    seed = receipt["inputs"]["seed_compiler"]
    require(seed["external"] is False and seed["compiler"] == {"path": str(seed_exe), "sha256": bootstrap.digest(seed_exe)}
            and receipt["inputs"]["seed"] == {"path": str(bootstrap.SEED_C), "sha256": bootstrap.digest(bootstrap.SEED_C)},
            "committed seed compiler")
    stage1, stage2 = stages
    stage3 = work / "stages/stage3" / stage2.name
    require(stage1 == work / ("yavo-selfhost" + bootstrap.EXE)
            and stage2 == work / "stages/stage2" / ("yavo-selfhost" + bootstrap.EXE), "producer paths")
    fixed = receipt["stages"]
    require(bootstrap.digest(stage2) == bootstrap.digest(stage3) == fixed["stage2_sha256"] == fixed["stage3_sha256"],
            "stage2/stage3 binaries")
    c1 = work / "stage1.c"
    c2, c3 = (p.with_name("yavo-selfhost.c") for p in (stage2, stage3))
    identity = {"bytes": c2.stat().st_size, "sha256": bootstrap.digest(c2)}
    require(fixed["stage2_c"] == fixed["stage3_c"] == identity and bootstrap.digest(c3) == identity["sha256"],
            "stage2/stage3 C")
    entry = work / "selfhost-src" / bootstrap.COMPILER_ENTRY
    cc = [zig, "cc", *bootstrap.CC_FLAGS["release"], "-I", ROOT / "compiler/runtime"]
    first = checks["build_yavo_frontend"]
    for label, record, argv, frontend in (
            ("build-seed-compiler", seed["build"], [*cc, bootstrap.SEED_C, "-o", seed_exe], False),
            ("seed-emit-stage1", first["emit"], [seed_exe, "emit-c", entry, "-o", c1], True),
            ("build-selfhost", first["command"], [*cc, c1, "-o", stage1], False),
            ("stage1-check-self", fixed["stage1_check"], [stage1, "check", entry], True),
            ("stage1-emit-stage2", fixed["stage1_emit"], [stage1, "emit-c", entry, "-o", c2], True),
            ("build-stage2", fixed["stage2_build"], [*cc, c2, "-o", stage2], False),
            ("stage2-emit-stage3", fixed["stage2_emit"], [stage2, "emit-c", entry, "-o", c3], True),
            ("build-stage3", fixed["stage3_build"], [*cc, c3, "-o", stage3], False)):
        require(bootstrap.succeeded(command(work, label, record, argv, frontend=frontend)), label)


def verify_fixture_inputs(inputs, cases):
    roots = {"fixtures": SELFHOST / "tests", "examples": SELFHOST / "examples", "source_prefixes": SELFHOST}
    names = {"fixtures": {c["file"] for c in cases}, "examples": {c["example"] for c in cases if "example" in c},
             "source_prefixes": {c["source_prefix"] for c in cases if "source_prefix" in c}}
    for group in roots:
        require(inputs[group] == {n: bootstrap.digest(roots[group] / n) for n in names[group]}, group)
    modules = bootstrap.fixture_modules(cases, "full-fixtures")
    require(inputs["fixture_modules"] == {str(p.relative_to(SELFHOST / "tests")): bootstrap.digest(p) for p in modules},
            "all imported fixture modules")
    standard = bootstrap.standard_library_sources()
    require(inputs.get("standard_library") == {str(p.relative_to(ROOT)): bootstrap.digest(p) for p in standard},
            "canonical standard library and embedder")


def verify(receipt, work, stages):
    inputs = receipt["inputs"]
    require(receipt.get("validation_tier") == "full-fixtures" and receipt.get("reference_mode") == "frozen-fixtures"
            and "stage0" not in inputs and "case_selection" not in receipt
            and not any(key.endswith("_application") for key in receipt), "tier and reference boundary")
    mf = SELFHOST / "tests/cases.json"
    require(inputs["manifest_sha256"] == bootstrap.digest(mf)
            and inputs["harness_sha256"] == bootstrap.digest(SELFHOST / "bootstrap.py"), "manifest and harness")
    cases = bootstrap.validate_cases(mf.read_bytes())
    verify_inventory(receipt, cases)

    zig = Path(inputs["zig"]["path"])
    verify_bootstrap(receipt, work, stages, zig)
    yavo_sources = {str(p.relative_to(ROOT)): bootstrap.digest(p) for p in SELFHOST.glob("*.yv")}
    require(inputs["yavo_sources"] == yavo_sources and inputs["runtime_generator_sha256"] == bootstrap.digest(SELFHOST / "embed_runtime.py"),
            "compiler sources and runtime generator")
    for key, parts, entry in (("compiler_bundle", bootstrap.COMPILER_PARTS, bootstrap.COMPILER_ENTRY),
                              ("lexer_unit_bundle", bootstrap.LEXER_UNIT_PARTS, bootstrap.LEXER_UNIT_ENTRY)):
        bundle = inputs[key]
        copied = work / "selfhost-src"
        require(bundle["directory"] == str(copied) and bundle["path"] == str(copied / entry)
                and bundle["parts"] == [{"file": p, "sha256": bootstrap.digest(SELFHOST / p)} for p in parts]
                and all(bootstrap.digest(copied / p["file"]) == p["sha256"] for p in bundle["parts"]), key)
    verify_fixture_inputs(inputs, cases)
    assembled = {}
    for case, row in zip(cases, receipt["cases"]):
        source = SELFHOST / "tests" / case["file"]
        if "source_prefix" in case:
            prefix = bootstrap.prefix_path(case).read_bytes()
            fixture = source.read_bytes()
            source = work / "programs" / case["id"] / "input.yv"
            require(source.read_bytes() == prefix + fixture and row["source_prefix"] == {
                "file": case["source_prefix"], "bytes": len(prefix), "sha256": hashlib.sha256(prefix).hexdigest(),
                "fixture_sha256": hashlib.sha256(fixture).hexdigest(), "preserved": True}, case["id"] + " assembled input")
            assembled[str(source)] = bootstrap.digest(source)
        verify_case(case, row, work, stages, zig, source)
    require(inputs["assembled_sources"] == assembled, "assembled source inventory")
    executable = sum(c["kind"] in ("run", "panic") for c in cases)
    return {"cases": len(cases), "executable": executable, "debug_release_runs": 2 * executable,
            "rejected": len(cases) - executable, "reject_output_checks": 4 * (len(cases) - executable),
            "manifest_sha256": inputs["manifest_sha256"]}


def main():
    import selfhost_driver as driver
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    args = parser.parse_args()
    path = args.bootstrap_output.resolve()
    if path.is_dir():
        path /= "receipt.json"
    dest = path.parent / "full-fixtures-verification.json"
    report = {"schema": "yavo-full-fixtures-verification/1", "status": "failed"}
    try:
        bound = {}
        drivers, qualification = driver.bootstrap_drivers(path, bound)
        require(all(driver.digest(p) == expected for p, expected in bound.items()), "bootstrap producer inputs changed during replay")
        require("full_fixtures" in qualification, "full-fixtures bootstrap required")
        report.update(qualification["full_fixtures"], bootstrap_receipt_sha256=qualification["receipt_sha256"],
                      stages={name: driver.digest(binary) for name, binary in drivers}, status="passed")
    except (KeyError, TypeError, OSError, ValueError) as error:
        report["error"] = str(error)
    driver.save(dest, report)
    print(json.dumps(report))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Replay the full generated-program and instrumented compiler sanitizer results."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
import selfhost_sanitize as gate
import core_environment
import csv_support as support
import csv_sanitize
from csv_receipt import require, artifact, verify_package
sys.path.insert(0, str(gate.ROOT / "tools/sanitizers"))
from selfhost_p0 import raw_streams, matches_output

ROOT, B, C = gate.ROOT, gate.BOOTSTRAP, gate.COMPILER_SANITIZER
DEFAULT = ROOT / "compiler/target/ci/selfhost-sanitizers"
ENV = {"ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:abort_on_error=0",
       "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "LC_ALL": "C"}


def verify_programs(work, bundle, detail):
    directory = work / "sanitizer"
    cc = Path(shutil.which("gcc")).resolve()
    flags = csv_sanitize.FLAGS
    require(detail["schema"] == "yavo-independent-sanitizer-validation/1"
            and detail["status"] == "passed" and detail["flags"] == flags
            and detail["sanitizer_environment"] == ENV
            and detail["source_revision"] == bundle["source_revision"].strip()
            and detail["repository_inputs"] == bundle["repository_inputs"]
            and detail["yavo_compiler"] == bundle["compiler"]
            and "p0_contract" not in detail, "full independent GCC runner identity")
    artifact(support, detail["bundle"], directory / "bundle.json")
    require((directory / "bundle.json").read_bytes() == (work / "bundle.json").read_bytes(), "runner bundle copy")
    artifact(support, detail["runtime"], directory / "yavo_rt.h")
    require((directory / "yavo_rt.h").read_bytes() == bundle["runtime"]["content"].encode(), "runner runtime copy")
    artifact(support, detail["validator"], gate.RUNNER)
    require(all(detail["c_compiler"].get(k) == v for k, v in support.identity(cc).items()), "runner GCC")
    version, _ = raw_streams(detail["c_compiler"]["version_receipt"], directory, "compiler-version", [cc, "--version"], directory, 0)
    require(version.decode().splitlines()[0] == detail["c_compiler"]["version"], "runner GCC version")
    libs = detail["c_compiler"]["runtime_libraries"]
    require(set(libs) == {"libasan.so", "libubsan.so", "libc.so.6", "libgcc_s.so.1"}, "runner library inventory")
    for name, identity in libs.items():
        if name in ("libasan.so", "libubsan.so") or "path" in identity:
            artifact(support, identity, Path(identity["path"]))
    control, cap = directory / "capability.c", directory / "capability"
    artifact(support, detail["capability_source"], control)
    artifact(support, detail["capability_artifact"], cap)
    raw_streams(detail["capability_build"], directory, "capability-build",
                [cc, *flags, control, "-lm", "-o", cap], directory, 0)
    require(set(detail["capabilities"]) == {"clean", "address", "undefined"}, "full sanitizer controls")
    for name, arg, marker in (("clean", None, None), ("address", "a", b"AddressSanitizer: heap-use-after-free"),
                               ("undefined", "u", b"runtime error: signed integer overflow")):
        row = detail["capabilities"][name]
        out, err = raw_streams(row["execution"], directory, "probe-" + name,
                               [cap] + ([arg] if arg else []), directory, 0 if marker is None else None)
        require(row["passed"] is True and (out == b"9\n" and not err if marker is None else
                row["execution"]["exit_code"] > 0 and marker in err), "full capability " + name)
    programs = {p["id"]: p for p in bundle["programs"]}
    require([r["id"] for r in detail["results"]] == sorted(programs)
            and detail["passed"] == len(programs) and detail["failed"] == 0, "full program inventory")
    for row in detail["results"]:
        p = programs[row["id"]]
        local = directory / p["id"]
        source, c, binary = local / "source.yv", local / "source.c", local / "program"
        for key, path in (("source", source), ("c", c), ("artifact", binary)):
            artifact(support, row[key], path)
        require(row["entry"] == p["entry"] and row["expected"] == p["expected"]
                and source.read_bytes() == p["source"].encode() and c.read_bytes() == p["c"].encode(),
                "full program source " + p["id"])
        raw_streams(row["build"], local, "build", [cc, *flags, "-I", directory, c, "-lm", "-o", binary], local, 0)
        cwd = local / "isolated-cwd" if p.get("isolated_cwd") else local
        run = row["execution"]
        out, err = raw_streams(run, local, "run", [binary], cwd, p["expected"]["exit_code"])
        require(run.get("fixture_environment") == p.get("environment"), "full program environment " + p["id"])
        if "environment" in p:
            expected_path = p["environment"].get("PATH", os.environ.get("PATH"))
            require(run["environment"]["PATH"] == expected_path
                    and run["environment"]["YAVO_ALLOC_CHECK"] == "1"
                    and all(run["environment"][k] == ENV[k] for k in ("ASAN_OPTIONS", "UBSAN_OPTIONS")),
                    "full program environment values " + p["id"])
        require(row["passed"] is True and row["artifact_unchanged"] is True
                and matches_output(p["expected"], out, err, run["exit_code"]), "full frozen runtime " + p["id"])
    return len(programs), cc


def compiler_command(work, label, row, argv, frontend=True):
    logs = work / "commands" / label
    require(row == json.loads((logs / "command.json").read_bytes())
            and row["argv"] == list(map(str, argv)) and row["cwd"] == str(ROOT)
            and row["timed_out"] is False and type(row["exit_code"]) is int
            and row["environment"]["YAVO_ALLOC_CHECK"] == row["environment"]["YAVO_NO_CACHE"] == "1"
            and (not frontend or row["environment"]["PATH"] == ""), "instrumented command " + label)
    result = {"record": row}
    for stream in ("stdout", "stderr"):
        data = (logs / stream).read_bytes()
        require(row[stream] == B.bytes_record(data), "instrumented stream " + label)
        result[stream] = data
    return result


def verify_compiler(work, report, bootstrap, cc, runtime):
    require(report["status"] == "passed" and report["schema"] == "yavo-selfhost-compiler-sanitizer-validation/1"
            and report["self_compilation_passed"] is True and report["json_diagnostics_passed"] is True
            and report["changed_inputs_and_outputs"] == [], "instrumented compiler status")
    source, stages = C.load_stage_inputs(B, bootstrap, {})
    build = work / "build"
    copies = report["isolated_build_inputs"]
    for row, original, copied in zip(copies, (stages["stage2_c"], runtime),
                                     (build / "stage2.c", build / "yavo_rt.h")):
        require(row["source_path"] == str(original) and row["copy_path"] == str(copied)
                and original.read_bytes() == copied.read_bytes()
                and row["source_sha256"] == row["copy_sha256"] == support.digest(copied), "instrumented compiler input copy")
    require(len(copies) == 2, "instrumented compiler copy inventory")
    defaults = build / "sanitizer-defaults.c"
    artifact(support, report["sanitizer_defaults"], defaults)
    wanted = (f'const char *__asan_default_options(void) {{ return {json.dumps(ENV["ASAN_OPTIONS"])}; }}\n'
              f'const char *__ubsan_default_options(void) {{ return {json.dumps(ENV["UBSAN_OPTIONS"])}; }}\n').encode()
    require(defaults.read_bytes() == wanted, "instrumented subprocess sanitizer options")
    compiler = build / "yavo-stage2-sanitized"
    artifact(support, report["artifact"], compiler)
    require(report["flags"] == csv_sanitize.FLAGS and report["sanitizer_environment"] == ENV
            and B.succeeded(compiler_command(work, "build-stage2", report["build"],
                [cc, *csv_sanitize.FLAGS, "-I", build, build / "stage2.c", defaults, "-lm", "-o", compiler], False)),
            "instrumented compiler build")
    generated = work / "self-compiled.c"
    fixed = report["self_compilation"]
    checked = compiler_command(work, "check-self", fixed["check"], [compiler, "check", source])
    emitted = compiler_command(work, "emit-self", fixed["emit"], [compiler, "emit-c", source, "-o", generated])
    require(C.same_result(checked, bootstrap["stages"]["stage1_check"])
            and C.same_result(emitted, bootstrap["stages"]["stage2_emit"])
            and generated.read_bytes() == stages["stage3_c"].read_bytes()
            and fixed["c_sha256"] == support.digest(generated), "instrumented fixed point")
    cases, rows = B.validate_cases(), report["cases"]
    baseline_rows = {r["id"]: r for r in bootstrap["cases"]}
    require([r["id"] for r in rows] == [c["id"] for c in cases], "instrumented case inventory")
    count = 0
    original = Path(bootstrap["work"])
    for case, row in zip(cases, rows):
        name = case["id"]
        baseline = baseline_rows[name]
        directory = original / "programs" / name
        fixture = directory / "input.yv" if "source_prefix" in case else gate.SELFHOST / "tests" / case["file"]
        require(row["kind"] == case["kind"] and row["passed"] is True
                and row["source_sha256"] == support.digest(fixture), "instrumented fixture identity " + name)
        checked = compiler_command(work, name + "-check", row["check"], [compiler, "check", fixture])
        require(B.fixture_check_matches(case, checked) and C.same_result(checked, baseline["stage2_check"]),
                "instrumented check " + name)
        if case["kind"] in ("run", "panic"):
            generated = work / "programs" / (name + ".c")
            emitted = compiler_command(work, name + "-emit", row["emit"], [compiler, "emit-c", fixture, "-o", generated])
            require(C.same_result(emitted, baseline["stage2_emit"])
                    and generated.read_bytes() == (directory / "stage2.c").read_bytes()
                    and row["c_sha256"] == support.digest(generated), "instrumented C " + name)
            count += 1
        else:
            require("emit" not in row, "unexpected rejected fixture emission")
    stress = C.stress_inputs()
    require([r["id"] for r in report["stress"]] == [s[0] for s in stress], "instrumented stress inventory")
    for row, (name, data, code, diagnostic) in zip(report["stress"], stress):
        fixture = work / "stress-inputs" / (name + ".yv")
        target = fixture.with_suffix(".c")
        require(fixture.read_bytes() == data and row["input_sha256"] == support.digest(fixture)
                and row["passed"] is True, "instrumented stress input")
        checked = compiler_command(work, "stress-" + name + "-check", row["check"], [compiler, "check", fixture])
        emitted = compiler_command(work, "stress-" + name + "-emit", row["emit"], [compiler, "emit-c", fixture, "-o", target])
        require(checked["record"]["exit_code"] == emitted["record"]["exit_code"] == code
                and checked["stdout"] == emitted["stdout"] == b"" and checked["stderr"] == emitted["stderr"]
                and not target.exists()
                and (B.fixture_check_matches({"kind": "reject", "diagnostic": diagnostic}, checked) if diagnostic
                     else checked["stderr"] == b"cannot read input\n"), "instrumented stress " + name)
    detail = report["json_diagnostics"]
    candidate_path = work / "json-diagnostics/receipt.json"
    artifact(support, detail["receipt"], candidate_path)
    candidate = json.loads(candidate_path.read_bytes())
    require(detail["status"] == "passed" and detail["total_commands"] == 186
            and candidate["status"] == "preliminary_passed" and candidate["passed"] == 98
            and candidate["text_passed"] == 80 and candidate["supplemental_passed"] == 8
            and len(candidate["commands"]) == 186
            and candidate["drivers"][0]["sha256"] == support.digest(compiler),
            "instrumented structured diagnostics")
    for row in candidate["commands"]:
        require(row["argv"][0] == str(compiler) and not row["timed_out"] and not row["launch_error"],
                "instrumented diagnostics command")
        for stream in ("stdout", "stderr"):
            artifact(support, row[stream], Path(row[stream]["path"]))
    require(report["case_total"] == report["case_passed"] == len(cases)
            and report["emission_total"] == report["emission_passed"] == count
            and report["stress_total"] == report["stress_passed"] == len(stress)
            and not any(report[k] for k in ("case_not_run", "emission_not_run", "stress_not_run")), "instrumented totals")
    return {"compiler_checks": len(cases), "compiler_emissions": count,
            "stress": len(stress), "diagnostic_executions": 186, "fixed_point": True}


def verify(output, bootstrap_output, archive):
    before = core_environment.inspect(ROOT, os.environ, require_source_free=True)
    bootstrap_path = bootstrap_output.resolve() / "receipt.json"
    bootstrap, programs, bound, runtime = gate.load_inputs(bootstrap_path)
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("run-")
            and (work / "receipt.json").read_bytes() == raw, "full sanitizer attempt")
    inputs = report["inputs"]
    require(report["schema"] == "yavo-selfhost-sanitizer-validation/1" and report["status"] == "passed"
            and report["formal"] is True and report["self_hosted"] is True
            and report["source_free_before"] == report["source_free_after"] == before
            and inputs["reference_mode"] == "frozen-fixtures" and "stage0" not in inputs
            and inputs["bootstrap_receipt"]["sha256"] == support.digest(bootstrap_path)
            and inputs["frontend"] == bootstrap["inputs"]["subset_compiler"]
            and inputs["runtime_sha256"] == support.digest(runtime)
            and report["inputs_unchanged_during_run"] is True and report["changed_inputs"] == [],
            "full qualified bootstrap")
    require(all(support.digest(p) == sha for p, sha in inputs["bound_files"].items())
            and all(inputs["bound_files"].get(p) == sha for p, sha in bound.items()), "full input identities")
    bundle_path = work / "bundle.json"
    require(report["bundle"] == {"path": str(bundle_path), "sha256": support.digest(bundle_path)}, "full bundle")
    bundle = json.loads(bundle_path.read_bytes())
    require(bundle["programs"] == programs and bundle["compiler"] == inputs["frontend"]
            and bundle["runtime"] == {"content": runtime.read_text(encoding="utf-8"), "sha256": support.digest(runtime)}
            and all(bundle["repository_inputs"].get(p) == sha for p, sha in bound.items()), "frozen bundle contents")
    detail_path = work / "sanitizer/report.json"
    require(report["detail"] == {"path": str(detail_path), "sha256": support.digest(detail_path)}, "full runner receipt")
    detail = json.loads(detail_path.read_bytes())
    count, cc = verify_programs(work, bundle, detail)
    require(report["results"] == detail["results"] and report["capabilities"] == detail["capabilities"]
            and report["passed"] == report["total"] == count and report["failed"] == report["not_run"] == 0,
            "full runner result totals")
    require(B.succeeded(compiler_command(work, "sanitize", report["execution"],
            [sys.executable, gate.RUNNER, bundle_path, "--cc", cc, "--jobs", "2", "--out", work / "sanitizer"], False)),
            "full runner command")
    compiler_path = work / "stage2-compiler/receipt.json"
    require(report["compiler_sanitizer_receipt"] == {"path": str(compiler_path), "sha256": support.digest(compiler_path)}
            and report["compiler_sanitizers"] == json.loads(compiler_path.read_bytes()), "compiler receipt identity")
    proof = verify_compiler(work / "stage2-compiler", report["compiler_sanitizers"], bootstrap, cc, runtime)
    return {"schema": "yavo-selfhost-sanitizers-verification/1", "status": "passed",
            "reference_mode": "frozen-fixtures", "bootstrap_receipt_sha256": support.digest(bootstrap_path),
            "receipt_sha256": support.sha(raw), "programs": count, "capability_controls": 3, **proof,
            "package": verify_package(output, archive, prefix="selfhost-sanitizers")}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bootstrap-output", type=Path, required=True)
    p.add_argument("--output", type=Path, default=DEFAULT)
    p.add_argument("--archive", type=Path)
    args = p.parse_args()
    output = args.output.resolve()
    archive = (args.archive or output.with_suffix(".tar.gz")).resolve()
    witness = archive.with_suffix(archive.suffix + ".verification.json")
    witness.unlink(missing_ok=True)
    try:
        result = verify(output, args.bootstrap_output, archive)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        result = {"status": "failed", "error": str(error)}
    support.save(witness, result)
    print(json.dumps(result))
    return int(result["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())

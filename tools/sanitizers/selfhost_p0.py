#!/usr/bin/env python3
"""Qualify the original complete P0 inventory from a cold, current C seed.

The Perl/Cargo exporter remains a historical reference path. This entry never
uses it. A seed-only export is explicitly preliminary, not sanitizer evidence.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import p0_contract as contract

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools/ci"))
sys.path.insert(0, str(ROOT / "tools/seed"))
import core_environment
import csv_support as execution
import seed


def require(condition, detail):
    if not condition:
        raise ValueError("P0 source-free evidence: " + str(detail))


def sha(path):
    return execution.digest(path)


def identity(path):
    return execution.identity(path)


def save(path, data):
    execution.save(path, data)


def snapshot():
    # Include all repository Yavo inputs, including sibling/imported modules,
    # and the actual build/validation inputs. No compiler/src or Cargo inputs.
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
         "*.yv", "selfhost/seed", "compiler/runtime", "compiler/toolchain.lock",
         contract.ORACLE, "tools/seed", "tools/sanitizers", "selfhost/bootstrap.py",
         "tools/ci/core_environment.py", "tools/ci/csv_support.py", "tools/ci/windows_support.py"],
        cwd=ROOT).decode("utf-8").split("\0")
    paths = sorted({name for name in names if name and not name.endswith(".md")
                    and "__pycache__" not in Path(name).parts})
    result = []
    for name in paths:
        path = ROOT / name
        require(path.is_file() and not path.is_symlink(), "missing/linked repository input " + name)
        result.append(contract.identity(path, ROOT))
    return result


def seed_paths(output):
    work = output / "seed-work/run"
    return work, output / "seed/receipt.json", work / "s2/yavo-selfhost"


def verify_seed(output):
    work, receipt_path, compiler = seed_paths(output)
    report = json.loads(receipt_path.read_bytes())
    parts = seed.compiler_parts()
    original = seed.load_record()
    require(seed.verify_record(original, parts) == {"current": True, "problems": []},
            "committed seed is not current")
    require(report["schema"] == "yavo-seed-build/1" and report["passed"] is True
            and report["bootstrapped_from"] == "committed seed"
            and report["seed_current"] is True
            and report["seed_check"] == {"current": True, "problems": []}, "seed producer")
    require(report["rust_hidden"]["reachable_after_scrub"] == {name: None for name in seed.RUST_TOOLS},
            "Rust-free seed build")
    for key in ("c1_equals_c2", "s1_equals_s2", "s1_run_hello", "driver_built_compiler_reproduces_c1"):
        require(report["checks"].get(key) is True, "seed check " + key)
    require(seed.source_records(parts, work / "src") == original["sources"]
            and sha(work / "include/yavo_rt.h") == original["runtime_header"]["sha256"],
            "seed compiler copied inputs")
    seed_hash = sha(seed.SEED_C)
    require(report["seed"]["sha256"] == seed_hash, "seed input hash")
    for role in ("c1", "c2", "c3"):
        path = work / role / "yavo-selfhost.c"
        require(sha(path) == seed_hash, role + " C fixed point")
        if role != "c3":
            require(report[role] == {"bytes": path.stat().st_size, "sha256": seed_hash}, role + " C identity")
    actual = sha(compiler)
    require(actual == report["s1_sha256"] == report["s2_sha256"]
            == sha(work / "s1/yavo-selfhost") == sha(output / "seed/yavo")
            == sha(output / "seed/yavo-selfhost"), "binary fixed point")
    zig = Path(report["zig"]["path"])
    version, _ = seed.parse_lock(seed.LOCK.read_text(encoding="utf-8"))
    require(zig == seed.zig_location(seed.yavo_home(), version).resolve()
            and report["zig"]["version"] == version and sha(zig) == report["zig"]["sha256"],
            "locked Zig identity")
    include = work / "include"
    cc_flags = seed.host_cc_flags()
    steps = [
        ("zig-version", [zig, "version"], None),
        ("build-s0-from-seed", [zig, "cc", *cc_flags, "-I", include, seed.SEED_C,
                                "-o", work / "s0/yavo-selfhost"], None),
        ("s0-emit-c1", [work / "s0/yavo-selfhost", "emit-c", "main.yv", "-o", work / "c1/yavo-selfhost.c"], work / "src"),
        ("build-s1", [zig, "cc", *cc_flags, "-I", include, work / "c1/yavo-selfhost.c",
                      "-o", work / "s1/yavo-selfhost"], None),
        ("s1-emit-c2", [work / "s1/yavo-selfhost", "emit-c", "main.yv", "-o", work / "c2/yavo-selfhost.c"], work / "src"),
        ("build-s2", [zig, "cc", *cc_flags, "-I", include, work / "c2/yavo-selfhost.c",
                      "-o", compiler], None),
        ("s1-check-hello", [work / "s1/yavo-selfhost", "check", "hello.yv"], work / "hello"),
        ("s1-run-hello", [work / "s1/yavo-selfhost", "run", "hello.yv", "--release"], work / "hello"),
        ("s1-build-compiler-with-driver", [work / "s1/yavo-selfhost", "build", "main.yv", "--release",
                                          "-o", work / "s3/yavo-selfhost"], work / "src"),
        ("driver-built-compiler-emits-c3", [work / "s3/yavo-selfhost", "emit-c", "main.yv", "-o",
                                            work / "c3/yavo-selfhost.c"], work / "src"),
    ]
    require(len(report["steps"]) == len(steps), "complete seed command inventory")
    for row, (label, argv, cwd) in zip(report["steps"], steps):
        require(row["label"] == label and row["argv"] == list(map(str, argv))
                and row["cwd"] == (str(cwd) if cwd is not None else None)
                and type(row["exit_code"]) is int and row["exit_code"] == 0
                and row["timed_out"] is False, "seed command " + label)
    return compiler, {"receipt": identity(receipt_path), "compiler": identity(compiler),
                      "seed_sha256": seed_hash, "fixed_c_sha256": seed_hash,
                      "s1_sha256": actual, "s2_sha256": actual, "zig": identity(zig)}


def export_bundle(output, compiler, qualification, before):
    current = contract.inventory(ROOT)
    generated = output / "generated"
    generated.mkdir()
    programs = []
    version, out, err = execution.execute([compiler, "--version"], output / "commands/compiler-version",
                                         ROOT, dict(os.environ), {"PATH": ""}, 20)
    require(version["exit_code"] == 0 and not version["timed_out"] and not version["launch_error"]
            and not err and out, "compiler version")
    for case in current["cases"]:
        source = ROOT / case["entry"]
        data = source.read_bytes()
        require(contract.sha(data) == case["source"]["sha256"], "source identity " + case["entry"])
        c = generated / (case["id"] + ".c")
        row, stdout, stderr = execution.execute([compiler, "emit-c", source, "-o", c],
                                                output / "commands" / case["id"], ROOT,
                                                dict(os.environ), {"PATH": ""}, 60)
        require(row["exit_code"] == 0 and not row["timed_out"] and not row["launch_error"]
                and not stdout and not stderr and c.is_file() and c.stat().st_size > 0,
                "C export " + case["entry"] + ": " + stderr.decode("utf-8", "replace"))
        code = c.read_bytes()
        programs.append({"id": case["id"], "entry": case["entry"],
                         "source_sha256": contract.sha(data), "source": data.decode("utf-8"),
                         "c_sha256": contract.sha(code), "c": code.decode("utf-8"),
                         "frontend": row, "expected": case["expected"]})
    require(snapshot() == before, "repository inputs changed during export")
    require(sha(compiler) == qualification["compiler"]["sha256"], "exporter identity changed")
    header = (ROOT / "compiler/runtime/yavo_rt.h").read_bytes()
    bundle = {"schema": "yavo-independent-sanitizer-bundle/1", "repository": str(ROOT),
              "exported_epoch": time.time(),
              "source_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True),
              "git_status": subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True),
              "compiler": {**qualification["compiler"], "version": out.decode("utf-8")},
              "compiler_version_command": version, "compiler_build": qualification,
              "repository_inputs": before, "programs": programs, "reference_mode": "source-free-seed",
              "runtime": {"name": "yavo_rt.h", "sha256": contract.sha(header), "content": header.decode("utf-8")},
              "scope": "Complete P0 independent sanitizer inputs exported by cold C-seed fixed-point compiler"}
    require(contract.validate_bundle(ROOT, bundle) == current, "complete frozen P0 contract")
    save(output / "bundle.json", bundle)
    return bundle


def verify_export(output, bundle, compiler, qualification, before):
    require(bundle["schema"] == "yavo-independent-sanitizer-bundle/1"
            and bundle["reference_mode"] == "source-free-seed"
            and bundle["compiler_build"] == qualification
            and bundle["repository_inputs"] == before, "export qualification")
    require({k: bundle["compiler"][k] for k in ("path", "bytes", "sha256")} == identity(compiler),
            "export compiler identity")
    current = contract.validate_bundle(ROOT, bundle)
    require([p["id"] for p in bundle["programs"]] == [c["id"] for c in current["cases"]],
            "export inventory/order")
    def command(label, row, argv):
        directory = output / "commands" / label
        require(json.loads((directory / "command.json").read_bytes()) == row
                and row["argv"] == list(map(str, argv)) and row["cwd"] == str(ROOT)
                and row["environment"] == {"PATH": ""} and row["stdin"] == {"kind": "devnull"}
                and row["exit_code"] == 0 and row["timed_out"] is False and row["launch_error"] is None,
                label + " actual frontend invocation")
        streams = []
        for name in ("stdout", "stderr"):
            path = directory / (name + ".bin")
            require(row[name] == identity(path), label + " " + name)
            streams.append(path.read_bytes())
        return streams
    out, err = command("compiler-version", bundle["compiler_version_command"], [compiler, "--version"])
    require(out.decode("utf-8") == bundle["compiler"]["version"] and not err, "compiler version output")
    for program in bundle["programs"]:
        source = ROOT / program["entry"]
        c = output / "generated" / (program["id"] + ".c")
        out, err = command(program["id"], program["frontend"], [compiler, "emit-c", source, "-o", c])
        require(not out and not err and sha(c) == program["c_sha256"]
                and c.read_bytes() == program["c"].encode("utf-8"), program["id"] + " generated C")
    return len(current["cases"])


def matches_output(expected, stdout, stderr, code):
    if type(code) is not int or code != expected["exit_code"] or stdout != expected["stdout"].encode("utf-8"):
        return False
    panic = expected.get("panic")
    if not panic:
        return stderr == expected.get("stderr", "").encode("utf-8")
    location = (rb":" + str(panic["line"]).encode() + rb":" + str(panic["column"]).encode()
                if panic.get("line") else rb":\d+:\d+")
    pattern = (re.escape(expected.get("stderr", "").encode("utf-8")) + rb"yavo panic \["
               + re.escape(panic["category"].encode()) + rb"\] at [^\n]+" + location + rb": [^\n]*\n")
    return re.fullmatch(pattern, stderr) is not None


def raw_streams(row, directory, prefix, argv, cwd, code=None):
    require(row["argv"] == list(map(str, argv)) and row["cwd"] == str(cwd)
            and row["stdin"] == {"kind": "devnull"} and row["timed_out"] is False
            and type(row["exit_code"]) is int and (code is None or row["exit_code"] == code), prefix + " command")
    paths = [directory / (prefix + "." + stream) for stream in ("stdout", "stderr")]
    for stream, path in zip(("stdout", "stderr"), paths):
        require(row[stream] == identity(path), prefix + " " + stream + " identity")
    return tuple(path.read_bytes() for path in paths)


def verify_sanitizer(output, bundle):
    directory = output / "sanitizers-run"
    report_path = directory / "report.json"
    report = json.loads(report_path.read_bytes())
    current = contract.validate_bundle(ROOT, bundle)
    require(report["schema"] == "yavo-independent-sanitizer-validation/1" and report["status"] == "passed"
            and report["source_revision"] == bundle["source_revision"].strip()
            and report["yavo_compiler"] == bundle["compiler"] and report["repository_inputs"] == bundle["repository_inputs"]
            and report["p0_contract"] == current, "runner identity and contract")
    require((directory / "bundle.json").read_bytes() == (output / "bundle.json").read_bytes()
            and report["bundle"] == identity(directory / "bundle.json")
            and report["runtime"] == identity(directory / "yavo_rt.h")
            and sha(directory / "yavo_rt.h") == bundle["runtime"]["sha256"]
            and report["validator"] == identity(ROOT / "tools/sanitizers/run.py"), "runner inputs")
    cc = Path(report["c_compiler"]["path"])
    require(cc == Path(shutil.which("gcc")).resolve()
            and {k: report["c_compiler"][k] for k in ("path", "bytes", "sha256")} == identity(cc),
            "independent GCC identity")
    flags = ["-std=c17", "-D_POSIX_C_SOURCE=200809L", "-DYV_ALLOC_CHECK=1", "-g", "-O1",
             "-fno-omit-frame-pointer", "-fno-strict-aliasing", "-fno-pie", "-no-pie",
             "-fsanitize=address", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-pthread"]
    require(report["flags"] == flags and report["sanitizer_environment"] ==
            {"ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:abort_on_error=0",
             "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "LC_ALL": "C"}, "sanitizer configuration")
    for name, marker in (("clean", None), ("address", b"AddressSanitizer: heap-use-after-free"),
                         ("undefined", b"runtime error: signed integer overflow")):
        row = report["capabilities"][name]
        args = [] if marker is None else ["a" if name == "address" else "u"]
        out, err = raw_streams(row["execution"], directory, "probe-" + name,
                               [directory / "capability", *args], directory, 0 if marker is None else None)
        require(row["passed"] is True and (out == b"9\n" and not err if marker is None
                else row["execution"]["exit_code"] > 0 and marker in err), name + " real sanitizer control")
    require(set(report["capabilities"]) == {"clean", "address", "undefined"}
            and report["capability_source"] == identity(directory / "capability.c")
            and report["capability_artifact"] == identity(directory / "capability"), "capability inventory")
    raw_streams(report["capability_build"], directory, "capability-build",
                [cc, *flags, directory / "capability.c", "-lm", "-o", directory / "capability"], directory, 0)
    by_id = {p["id"]: p for p in bundle["programs"]}
    rows = report["results"]
    require(len(rows) == len(by_id) and {r["id"] for r in rows} == set(by_id), "complete sanitizer results")
    for row in rows:
        p = by_id[row["id"]]
        local = directory / row["id"]
        binary, source, c = local / "program", local / "source.yv", local / "source.c"
        require(row["entry"] == p["entry"] and row["expected"] == p["expected"]
                and row["source"] == identity(source) and sha(source) == p["source_sha256"]
                and row["c"] == identity(c) and sha(c) == p["c_sha256"]
                and row["artifact"] == identity(binary), row["id"] + " product identity")
        raw_streams(row["build"], local, "build", [cc, *flags, "-I", directory, c, "-lm", "-o", binary], local, 0)
        out, err = raw_streams(row["execution"], local, "run", [binary], ROOT / "compiler",
                               p["expected"]["exit_code"])
        require(row["passed"] is True and row["artifact_unchanged"] is True
                and matches_output(p["expected"], out, err, row["execution"]["exit_code"]), row["id"] + " frozen output")
    coverage = contract.coverage(current, rows)
    require(report["p0_coverage"] == coverage and report["passed"] == len(by_id)
            and report["failed"] == 0 and coverage["status"] == "passed", "sanitizer coverage")
    return {"receipt": identity(report_path), "cases": len(by_id), "coverage": coverage,
            "capability_controls": 3, "independent_gcc": identity(cc)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/p0-selfhost")
    parser.add_argument("--export-only", action="store_true", help="cold seed and export preflight; never formal sanitizer qualification")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("choose a fresh output directory")
    output.mkdir(parents=True)
    report = {"schema": "yavo-source-free-p0/1", "status": "running", "formal": not args.export_only,
              "reference_mode": "source-free-seed", "checks": []}
    path = output / "receipt.json"
    save(path, report)
    try:
        require(sys.platform == "linux", "P0 independent sanitizer job requires Linux")
        report["environment_before"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
        before = snapshot()
        report["source_revision"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        argv = [sys.executable, ROOT / "tools/seed/seed.py", "build", "--require-current",
                "--work", output / "seed-work", "--keep-work", "--output", output / "seed"]
        row, _, err = execution.execute(argv, output / "commands/seed", ROOT, dict(os.environ), {}, 1800)
        report["seed_command"] = row
        require(row["exit_code"] == 0 and not row["timed_out"] and not row["launch_error"],
                "cold seed build failed: " + err.decode("utf-8", "replace")[-2000:])
        compiler, qualification = verify_seed(output)
        report["producer"] = qualification
        report["checks"].append({"id": "cold_seed_fixed_point", "passed": True})
        bundle = export_bundle(output, compiler, qualification, before)
        report["bundle"] = identity(output / "bundle.json")
        report["exported_cases"] = len(bundle["programs"])
        report["checks"].append({"id": "complete_frozen_p0_export", "passed": True})
        save(path, report)
        if not args.export_only:
            row, _, err = execution.execute([sys.executable, ROOT / "tools/sanitizers/run.py", output / "bundle.json",
                                              "--cc", "gcc", "--jobs", "2", "--p0-root", ROOT,
                                              "--out", output / "sanitizers-run"],
                                             output / "commands/sanitizers", ROOT, dict(os.environ), {}, 1800)
            report["sanitizer_command"] = row
            require(row["exit_code"] == 0 and not row["timed_out"] and not row["launch_error"],
                    "independent sanitizer run failed: " + err.decode("utf-8", "replace")[-2000:])
            report["sanitizers"] = verify_sanitizer(output, bundle)
            report["checks"].append({"id": "independent_sanitizer_results", "passed": True})
        require(snapshot() == before and verify_seed(output)[1] == qualification
                and identity(output / "bundle.json") == report["bundle"], "inputs or producer changed")
        require(verify_export(output, bundle, compiler, qualification, before) == report["exported_cases"],
                "complete export replay")
        report["environment_after"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
        report["checks"].append({"id": "inputs_and_environment_unchanged", "passed": True})
        report["status"] = "preliminary_exported" if args.export_only else "passed"
    except Exception as error:
        report.update(status="failed", error=str(error))
    save(path, report)
    print(json.dumps({"status": report["status"], "exported_cases": report.get("exported_cases", 0),
                      "error": report.get("error"), "receipt": str(path)}, ensure_ascii=False))
    return 0 if report["status"] in ("passed", "preliminary_exported") else 1


if __name__ == "__main__":
    sys.exit(main())

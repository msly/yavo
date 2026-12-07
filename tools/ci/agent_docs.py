#!/usr/bin/env python3
"""Compile the starter guide verbatim and check its high-impact ownership rules."""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import re
import tempfile

import selfhost_driver as driver
from csv_support import execute, sha

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs/agent-start.md"
CASES = ROOT / "tools/ci/agent-doc-cases.json"
CI = ROOT / "compiler/target/ci"


def run(argv, input_data, directory, environment, timeout=120):
    directory.mkdir(parents=True, exist_ok=True)
    overrides = {"YAVO_ALLOC_CHECK": "1"}
    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        command, stdout, stderr = execute(argv, Path(temporary) / "command", ROOT, environment,
                                          overrides, timeout, stdin=input_data)
    record = {key: command[key] for key in ("argv", "cwd", "elapsed_seconds", "exit_code", "timed_out", "launch_error")}
    record["environment_overrides"] = overrides
    for name, data in (("stdin", input_data), ("stdout", stdout), ("stderr", stderr)):
        (directory / name).write_bytes(data)
        record[name] = {"bytes": len(data), "sha256": sha(data), "base64": base64.b64encode(data).decode()}
    driver.save(directory / "command.json", record)
    return record, stdout, stderr


def errors_for_source(stdout, source_sha256):
    try:
        document = json.loads(stdout)
    except (ValueError, UnicodeError):
        return []
    if (not isinstance(document, dict) or document.get("schema") != "yavo-diagnostics/p0"
            or document.get("source_sha256") != source_sha256 or not isinstance(document.get("diagnostics"), list)):
        return []
    return [item for item in document["diagnostics"] if isinstance(item, dict) and item.get("severity") == "ERROR"]


def check_guide(compiler, output, guide, case_bytes):
    output.mkdir(parents=True, exist_ok=True)
    examples = {}
    for match in re.finditer(rb"^```yv example=([a-z0-9_/.]+)\n(.*?)^```\n", guide, re.M | re.S):
        name, data = match[1].decode(), match[2]
        if Path(name).is_absolute() or ".." in Path(name).parts or name in examples:
            raise ValueError("unsafe or repeated example path")
        examples[name] = data
    if len(examples) != 5:
        raise ValueError("starter guide must contain exactly five source blocks")
    cases = json.loads(case_bytes)
    ids = [case["id"] for case in cases]
    if len(ids) != 12 or len(set(ids)) != len(ids) or any(not re.fullmatch(r"[a-z0-9_]+", name) for name in ids):
        raise ValueError("expected twelve distinct starter-guide case IDs")
    sources = output / "sources"
    for name, data in examples.items():
        path = sources / name
        if not path.resolve().is_relative_to(sources.resolve()):
            raise ValueError("example path escapes source directory")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    environment = dict(os.environ)
    for key in ("YAVO_CC", "YAVO_UPDATE_BASELINE", "YAVO_NO_CACHE", "YAVO_CACHE_TRACE", "OPENAI_API_KEY", "CODEX_API_KEY"):
        environment.pop(key, None)
    results = []
    for case in cases:
        entry = sources / case["entry"]
        if ".." in Path(case["entry"]).parts or Path(case["entry"]).is_absolute():
            raise ValueError("unsafe case entry")
        if not entry.resolve().is_relative_to(sources.resolve()):
            raise ValueError("case path escapes source directory")
        if "source" in case:
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_bytes(case["source"].encode("utf-8"))
        item = {"id": case["id"], "kind": case["kind"], "source_sha256": driver.digest(entry), "passed": False}
        directory = output / "commands" / case["id"]
        if "error" in case:
            record, stdout, stderr = run([str(compiler), "check", str(entry), "--json"], b"", directory / "check", environment)
            errors = errors_for_source(stdout, item["source_sha256"])
            codes = [error.get("code") for error in errors]
            item.update(check=record, expected_diagnostic=case["error"], observed_diagnostics=codes,
                        primary=errors[0].get("primary") if errors else None)
            item["passed"] = (driver.completed(record, code=1) and not stderr
                              and codes[:1] == [case["error"]])
        else:
            binary = output / "bin" / (case["id"] + driver.EXE)
            binary.parent.mkdir(parents=True, exist_ok=True)
            binary.unlink(missing_ok=True)
            record, _, _ = run([str(compiler), "build", str(entry), "-o", str(binary)], b"", directory / "build", environment)
            item["build"] = record
            if driver.completed(record) and binary.is_file():
                executed, stdout, stderr = run([str(binary)], case["stdin"].encode(), directory / "run", environment, 10)
                item.update(run=executed, binary_sha256=driver.digest(binary), expected_stdout=case["stdout"])
                item["passed"] = driver.completed(executed) and stdout == case["stdout"].encode() and stderr == b""
        results.append(item)
        print(case["id"] + ": " + ("PASS" if item["passed"] else "FAIL"), flush=True)
    passed = sum(case["passed"] for case in results)
    report = {"schema_version": 1, "kind": "yavo.agent-docs.ci", "status": "passed" if passed == len(cases) else "failed",
              "passed": passed, "failed": len(cases) - passed, "total": len(cases), "results": results,
              "compiler_sha256": driver.digest(compiler), "guide_sha256": sha(guide),
              "source_blocks": {name: sha(data) for name, data in examples.items()},
              "cases_sha256": sha(case_bytes)}
    driver.save(output / "receipt.json", report)
    print(json.dumps({key: report[key] for key in ("status", "passed", "failed", "total")}))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--compiler", type=Path, help="check an individual compiler (defaults to the Rust reference)")
    group.add_argument("--bootstrap-output", type=Path, help="check both compilers bound by a successful bootstrap")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    guide, cases = GUIDE.read_bytes(), CASES.read_bytes()
    if args.bootstrap_output is None:
        compiler = args.compiler or ROOT / "compiler/target/release" / ("yavo" + driver.EXE)
        output = args.output or CI / "agent-docs"
        report = check_guide(compiler.resolve(), output.resolve(), guide, cases)
        return 0 if report["status"] == "passed" else 1

    output = (args.output or CI / "selfhost-agent-docs").resolve()
    report = {"schema": "yavo-selfhost-agent-docs/1", "host": driver.host_key(), "status": "running", "producers": {}}
    driver.save(output / "receipt.json", report)
    bound = {}
    try:
        drivers, report["bootstrap"] = driver.bootstrap_drivers(args.bootstrap_output, bound)
        report["guide_sha256"] = sha(guide)
        report["cases_sha256"] = sha(cases)
        bound[str(GUIDE)] = report["guide_sha256"]
        bound[str(CASES)] = report["cases_sha256"]
        for label, compiler in drivers:
            stage = check_guide(compiler, output / label, guide, cases)
            report["producers"][label] = {**driver.bind(bound, compiler), "status": stage["status"],
                                          "passed": stage["passed"], "total": stage["total"],
                                          "receipt_sha256": driver.digest(output / label / "receipt.json")}
        if any(driver.digest(path) != expected for path, expected in bound.items()):
            raise ValueError("starter guide inputs changed during validation")
        report["total"] = sum(stage["total"] for stage in report["producers"].values())
        report["passed"] = sum(stage["passed"] for stage in report["producers"].values())
        report["failed"] = report["total"] - report["passed"]
        report["status"] = "failed" if report["failed"] else "passed"
    except Exception as error:
        report.update(status="failed", error=repr(error))
        raise
    finally:
        driver.save(output / "receipt.json", report)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Qualify help, --version and toolchain status on the actual bootstrap producers."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as execution
import selfhost_diagnostics as diagnostics
import selfhost_driver as driver

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "selfhost/tests/cliinfo86"
CASE_COUNT = 22
TARGETS_FROM = ROOT / "selfhost/tests/buildtarget84/cases.json"
HOME_VARIABLE = "USERPROFILE" if os.name == "nt" else "HOME"
TEMP_VARIABLE = "TEMP" if os.name == "nt" else "TMPDIR"


def require(test, message):
    if not test:
        raise ValueError(message)


def load_contract():
    manifest = json.loads((SUITE / "cases.json").read_bytes())
    require(manifest["schema"] == "yavo-cliinfo86-cases/1", "manifest schema")
    ids = [case["id"] for case in manifest["cases"]]
    require(len(ids) == len(set(ids)) == manifest["case_count"] == CASE_COUNT, "case inventory")
    targets = json.loads(TARGETS_FROM.read_bytes())["targets"]
    require(", ".join(targets) in "\n".join(manifest["help_lines"]), "help lists the six build targets")
    for case in manifest["cases"]:
        expected = case["expected"]
        require(isinstance(expected["exit"], int) and ("stderr" in expected) != ("stderr_prefix" in expected),
                "exactly one stderr expectation: " + case["id"])
        require(expected["exit"] == 0 or expected["stdout"] == "", "failures print nothing on stdout: " + case["id"])
        require(set(case["setup"]) <= {"dummy_default_zig", "hello_source"}, "known setup: " + case["id"])
        if "@zig_path" in expected["stdout"] + expected.get("stderr", ""):
            require("path_home" in case, "path expectation needs a home: " + case["id"])
    commands = {tuple(case["arguments"][:1]) for case in manifest["cases"]}
    require({("help",), ("-h",), ("--help",), ("--version",), ("-V",), ("toolchain",)} <= commands, "entry coverage")
    return manifest


def join_path(parent, name):
    # The documented composition rule of the driver: add "/" unless the parent
    # is empty or already ends with a separator.
    if parent and not parent.endswith(("/", "\\")):
        parent += "/"
    return parent + name


def expected_zig_path(home, version):
    folder = "zig-" + driver.host_key() + "-" + version
    return join_path(join_path(join_path(home, "toolchains"), folder), "zig" + driver.EXE)


def materialize(manifest, case, cwd, installed, version, runtime12):
    fresh = cwd / "fresh-home"
    scratch = cwd / "scratch"
    fresh.mkdir(parents=True)
    scratch.mkdir()
    tokens = {"@installed": str(installed), "@fresh": str(fresh)}

    def value(text):
        for token, replacement in tokens.items():
            if text == token or text.startswith(token + "/"):
                return replacement + text[len(token):]
        return text

    environment = {"PATH": str(scratch / "no-tools"), TEMP_VARIABLE: str(scratch)}
    if os.name == "nt":
        environment["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
    for name, text in case["environment"].items():
        environment[HOME_VARIABLE if name == "@homevar" else name] = value(text)
    if "dummy_default_zig" in case["setup"]:
        dummy = Path(expected_zig_path(str(fresh / ".yavo"), version))
        dummy.parent.mkdir(parents=True)
        dummy.write_bytes(b"")
    if "hello_source" in case["setup"]:
        (cwd / "hello.yv").write_bytes(manifest["hello_source"].encode("utf-8"))
    path = expected_zig_path(value(case["path_home"]), version) if "path_home" in case else None
    host = driver.host_key()

    def expand(text):
        text = text.replace("@zig_path", path or "@zig_path")
        return text.replace("@zig", version)

    help_text = "\n".join(manifest["help_lines"]).replace("@host", host).replace("@exe", "zig" + driver.EXE)
    help_text = help_text.replace("@zig", version) + "\n"
    version_text = manifest["version_line"].replace("@zig", version).replace("@runtime12", runtime12) + "\n"
    expected = dict(case["expected"])
    expected["stdout"] = {"@help": help_text, "@version": version_text}.get(expected["stdout"], expand(expected["stdout"]))
    for key in ("stderr", "stderr_prefix"):
        if key in expected:
            expected[key] = expand(expected[key])
    arguments = ["out" if a == "@out" else a for a in case["arguments"]]
    return arguments, environment, expected


def run_case(manifest, case, compiler, cwd, log, installed, version, runtime12, timeout, row):
    arguments, environment, expected = materialize(manifest, case, cwd, installed, version, runtime12)
    before = diagnostics.inventory(cwd)
    rec, out, err = execution.execute([compiler, *arguments], log, cwd, {}, environment, timeout)
    row.update(command=rec, arguments=arguments,
               environment={k: v for k, v in environment.items() if k not in ("PATH", "SYSTEMROOT")})
    require(not rec["timed_out"] and not rec["launch_error"], "timeout or launch failure")
    require(rec["exit_code"] == expected["exit"], f"exit {rec['exit_code']} != {expected['exit']}; stderr={err[:300]!r}")
    require(out == expected["stdout"].encode("utf-8"), f"stdout {out[:400]!r}")
    if "stderr" in expected:
        require(err == expected["stderr"].encode("utf-8"), f"stderr {err[:400]!r}")
    else:
        require(err.startswith(expected["stderr_prefix"].encode("utf-8")), f"stderr prefix {err[:400]!r}")
    after = diagnostics.inventory(cwd)
    require(after == before, "filesystem effects: " + repr(sorted(set(after) ^ set(before))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--candidate", type=Path, help="one compiler; preliminary result only")
    modes.add_argument("--bootstrap-output", type=Path)
    modes.add_argument("--check-contract", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-cliinfo")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args()
    manifest = load_contract()
    if args.check_contract:
        print(f"cliinfo86 contract: {len(manifest['cases'])} cases")
        return 0
    out = args.output.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    report = {"schema": "yavo-cliinfo86-result/1", "status": "running", "host": driver.host_key(), "cases": []}
    bound = {}

    def save():
        driver.save(out / "receipt.json", report)

    try:
        version = driver.lock_version()
        runtime12 = hashlib.sha256((ROOT / "compiler/runtime/yavo_rt.h").read_bytes()).hexdigest()[:12]
        for path in (SUITE / "cases.json", TARGETS_FROM, ROOT / "compiler/toolchain.lock",
                     ROOT / "compiler/runtime/yavo_rt.h", Path(__file__)):
            driver.bind(bound, path)
        if args.candidate:
            drivers = [("candidate", args.candidate.resolve())]
            zig = driver.installed_zig(version)
        else:
            drivers, report["bootstrap"] = driver.bootstrap_drivers(args.bootstrap_output, bound)
            zig = Path(report["bootstrap"]["zig"]["path"])
        require(zig.is_file() and zig.parent.name == "zig-" + driver.host_key() + "-" + version, "locked host Zig")
        installed = zig.parent.parent.parent
        report["installed_home"] = str(installed)
        report["drivers"] = [{"id": label, **driver.bind(bound, binary)} for label, binary in drivers]
        with tempfile.TemporaryDirectory(prefix="yavo-cliinfo-") as temp:
            for label, binary in drivers:
                for case in manifest["cases"]:
                    row = {"id": case["id"], "driver": label, "passed": False}
                    try:
                        run_case(manifest, case, binary, Path(temp) / label / case["id"], out / "commands" / label / case["id"],
                                 installed, version, runtime12, args.timeout, row)
                        row["passed"] = True
                    except Exception as error:
                        row["error"] = repr(error)
                    report["cases"].append(row)
                    print(label + "/" + case["id"] + ": " + ("PASS" if row["passed"] else row["error"]), flush=True)
        require(all(execution.digest(path) == sha for path, sha in bound.items()), "bound input changed")
        report["case_count"] = len(report["cases"])
        report["passed"] = sum(r["passed"] for r in report["cases"])
        report["failed"] = report["case_count"] - report["passed"]
        require(report["case_count"] == CASE_COUNT * len(drivers) and not report["failed"], "failed or missing cases")
        report["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as error:
        report.update(status="failed", error=repr(error))
        print("FAIL: " + repr(error), flush=True)
    finally:
        report["input_identities"] = bound
        save()
    print(f"cliinfo86: {report.get('passed', 0)}/{report.get('case_count', 0)} {report['status']}")
    return 0 if report["status"] in ("preliminary_passed", "passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

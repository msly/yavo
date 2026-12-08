#!/usr/bin/env python3
"""Replay the seven frozen bootstrap applications against their qualified producers."""
import argparse
import hashlib
import json
import os
from pathlib import Path

import csv_support
import selfhost_driver as driver
import test_summary
from full_fixture_receipt import bootstrap

ROOT = bootstrap.ROOT
ENVIRONMENT = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"}
MODES = ("debug", "release")
STAGES = {"test-summary": "stage1", "unit-conversion": "stage2", "text-diff": "stage2",
          "sliding-median": "stage2", "atomic-ledger": "stage2", "csv-check": "stage2", "dep-index": "stage2"}


def require(condition, message):
    if not condition:
        raise ValueError("full application evidence: " + str(message))


def raw_command(directory, row, argv, cwd, environment, exit_code, stdin=None):
    require(row == json.loads((directory / "command.json").read_bytes()), str(directory) + " command log")
    require(row["argv"] == list(map(str, argv)) and row["cwd"] == str(cwd)
            and row["environment"] == environment, str(directory) + " invocation")
    require(type(row["exit_code"]) is int and row["exit_code"] == exit_code and row["timed_out"] is False
            and row["launch_error"] is None, str(directory) + " completion")
    if stdin is None:
        require(row["stdin"] == {"kind": "devnull"}, str(directory) + " standard input")
    else:
        path = directory / "stdin.bin"
        require(row["stdin"] == csv_support.identity(path) and path.read_bytes() == stdin,
                str(directory) + " input bytes")
    for stream in ("stdout", "stderr"):
        require(row[stream] == csv_support.identity(directory / (stream + ".bin")), str(directory) + " " + stream)
    return (directory / "stdout.bin").read_bytes(), (directory / "stderr.bin").read_bytes()


def sources_and_cases(slug, module):
    if slug == "test-summary":
        cases, _, _ = test_summary.frozen_oracle()
        return module.APP / "main.yv", cases
    entry = module.APP / "main.yv" if slug == "unit-conversion" else module.APP
    return entry, module.load_scenarios()


def expected_files(contents, blobs):
    snapshot = {}
    for name, data in contents.items():
        path = Path(name)
        if path.is_absolute():
            # test-summary's two repository logs are read in place.
            require(path.read_bytes() == data, str(path) + " repository input")
            continue
        for parent in path.parents:
            if parent != Path("."):
                snapshot[parent.as_posix()] = {"kind": "directory"}
        if data is None:
            snapshot[path.as_posix()] = {"kind": "directory"}
        else:
            digest = hashlib.sha256(data).hexdigest()
            require((blobs / digest).read_bytes() == data, str(path) + " archived input")
            snapshot[path.as_posix()] = {"kind": "file", "sha256": digest, "bytes": len(data)}
    return snapshot


def scenario(slug, module, case):
    if slug == "test-summary":
        args, contents, wanted = test_summary.load_case(case)
        return args, contents, None, wanted["exit"], test_summary.expected_stdout(wanted), wanted
    if slug == "text-diff":
        args, contents, (exit_code, stdout, stderr) = module.load_case(case)
        return args, contents, None, exit_code, stdout, stderr
    return ([], {}, case["stdin"].encode("ascii"), case["exit_code"],
            case["stdout"].encode("ascii"), case["stderr"].encode("ascii"))


def replay_program(slug, module, row, compiler, zig, directory):
    entry, cases = sources_and_cases(slug, module)
    require(cases and row["passed"] is True and row["application"] == str(module.APP)
            and row["compiler"] == csv_support.identity(compiler) and "stage0" not in row, slug + " producer")
    commands = directory / "commands"
    generated = directory / (slug + ".c")
    require(row["generated_c"] == csv_support.identity(generated) and generated.stat().st_size > 0,
            slug + " generated C")
    raw_command(commands / "emit", row["emit"], [compiler, "emit-c", entry, "-o", generated], ROOT,
                {**ENVIRONMENT, "PATH": ""}, 0)
    require(set(row["builds"]) == set(row["binaries"]) == set(MODES), slug + " build modes")
    binaries = {}
    for mode in MODES:
        binary = directory / mode / "selfhost" / ("yavo-" + slug + bootstrap.EXE)
        require(set(row["builds"][mode]) == {"selfhost"} and row["binaries"][mode] == csv_support.identity(binary)
                and binary.stat().st_size > 0, slug + " " + mode + " binary")
        raw_command(commands / ("build-" + mode), row["builds"][mode]["selfhost"],
                    [zig, "cc", *bootstrap.CC_FLAGS[mode], "-I", ROOT / "compiler/runtime", generated, "-o", binary],
                    ROOT, ENVIRONMENT, 0)
        binaries[mode] = binary
    names = [c["id"] for c in cases]
    require([item["id"] for item in row["scenarios"]] == names and len(names) == len(set(names)),
            slug + " scenario inventory")
    stderr_digests = None
    if slug == "test-summary":
        freeze = ROOT / "selfhost/tests/applications/test-summary-stderr.json"
        require(driver.digest(freeze) == module.STDERR_FREEZE_SHA256, "test-summary historical stderr inventory")
        stderr_digests = json.loads(freeze.read_bytes())["stderr_sha256"]
        require(set(stderr_digests) == set(names), "test-summary historical scenario IDs")
    applicable = 0
    for case, item in zip(cases, row["scenarios"]):
        name = case["id"]
        if os.name not in case.get("platforms", [os.name]):
            require(item == {"id": name, "applicable": False}, name + " host-specific omission")
            continue
        require(item["applicable"] is True and set(item["modes"]) == set(MODES), name + " scenario modes")
        args, contents, stdin, exit_code, stdout, stderr = scenario(slug, module, case)
        files = expected_files(contents, directory / "blobs")
        applicable += 1
        observed = []
        for mode in MODES:
            run = item["modes"][mode]
            require(run["matches_expectation"] is True and "stage0" not in run and "matches_stage0" not in run,
                    name + " frozen expectation")
            require(run["inputs_before"] == run["inputs_after"] == files, name + " working directory contents")
            place = directory / "cases" / name / mode
            out, err = raw_command(commands / ("run-" + name + "-" + mode), run["selfhost"],
                                   [binaries[mode], *args], place, ENVIRONMENT, exit_code, stdin)
            correct_err = test_summary.stderr_matches(err, stderr) if slug == "test-summary" else err == stderr
            if stderr_digests is not None:
                correct_err = correct_err and hashlib.sha256(err).hexdigest() == stderr_digests[name]
            require(out == stdout and correct_err, name + " frozen stdout/stderr")
            observed.append((out, err))
        require(observed[0] == observed[1], name + " Debug/Release byte agreement")
    require(applicable > 0 and row["applicable"] == applicable and row["executions"] == 2 * applicable,
            slug + " execution totals")
    return {"scenarios": len(cases), "applicable": applicable, "ordinary_executions": 2 * applicable,
            "cleanup_executions": 0, "executions": 2 * applicable, "release_rebuilds": 0, "cleanup_controls": 0}


def verify(application_output, bootstrap_output):
    import full_applications
    bound = {}
    stages, upstream = driver.bootstrap_drivers(bootstrap_output, bound)
    require(upstream.get("reference_mode") == "frozen-fixtures" and "full_fixtures" in upstream,
            "complete frozen semantic bootstrap required")
    compilers = dict(stages)
    producers = {stage: {"path": str(path), "sha256": bound[str(path)]} for stage, path in stages}
    zig = {key: upstream["zig"][key] for key in ("path", "sha256")}
    path = application_output / "receipt.json"
    raw = path.read_bytes()
    receipt_hash = hashlib.sha256(raw).hexdigest()
    record = json.loads(raw)
    require(record["schema"] == "yavo-frozen-applications/1" and record["status"] == "passed"
            and record["reference_mode"] == "frozen-fixtures" and "stage0" not in record, "completion and scope")
    require(record["bootstrap_receipt_sha256"] == upstream["receipt_sha256"] and record["producers"] == producers
            and record["zig"] == zig, "bootstrap and producer identities")
    inputs = full_applications.application_inputs()
    require(record["inputs"] == inputs, "application inputs")
    work = Path(record["work"])
    require(work.is_dir() and work == work.resolve() and work.parent == application_output
            and work.name.startswith("run-"), "application work directory")
    require({slug: stage for slug, (_, stage) in full_applications.APPLICATIONS.items()} == STAGES
            and set(record["applications"]) == set(STAGES), "seven application identities and stages")
    results = {}
    for slug, (name, stage) in full_applications.APPLICATIONS.items():
        directory = work / slug
        require(directory.is_dir() and directory == directory.resolve(), slug + " application directory")
        result_path = directory / "result.json"
        contents = result_path.read_bytes()
        sha = hashlib.sha256(contents).hexdigest()
        binding = record["applications"][slug]
        require(binding["producer"] == stage and binding["result_sha256"] == sha, slug + " result identity")
        bound[str(result_path)] = sha
        row = json.loads(contents)
        module = bootstrap.application_module(name)
        if slug in ("csv-check", "dep-index"):
            counts = module.verify_frozen(row, compilers[stage], Path(zig["path"]), directory, bootstrap.CC_FLAGS,
                                          bootstrap.EXE)
        else:
            counts = replay_program(slug, module, row, compilers[stage], Path(zig["path"]), directory)
        results[slug] = {**counts, "producer": stage, "result_sha256": sha}
    bound[str(path)] = receipt_hash
    require(all(driver.digest(p) == h for p, h in {**inputs, **bound}.items()), "inputs changed during replay")
    return {"bootstrap_receipt_sha256": upstream["receipt_sha256"], "application_receipt_sha256": receipt_hash,
            "applications": results, "executions": sum(r["executions"] for r in results.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--application-output", type=Path, required=True)
    args = parser.parse_args()
    directory = args.application_output.resolve()
    report = {"schema": "yavo-frozen-applications-verification/1", "status": "failed"}
    try:
        report.update(verify(directory, args.bootstrap_output.resolve()), status="passed")
    except (KeyError, TypeError, OSError, ValueError) as error:
        report["error"] = str(error)
    driver.save(directory / "full-applications-verification.json", report)
    print(json.dumps(report))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

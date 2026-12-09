#!/usr/bin/env python3
"""Recheck the independent test-summary CLI qualification and its portable archive."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tarfile

import test_summary as app


def require(condition, message):
    if not condition:
        raise ValueError("test-summary evidence: " + str(message))


def raw_command(directory, row, argv, cwd, overrides, code):
    require(row == json.loads((directory / "command.json").read_bytes()), str(directory) + " command log")
    require(row["argv"] == list(map(str, argv)) and row["cwd"] == str(cwd)
            and row["environment_overrides"] == overrides, str(directory) + " invocation")
    require(type(row["exit_code"]) is int and row["exit_code"] == code
            and row["timed_out"] is False and row["launch_error"] is None, str(directory) + " completion")
    for stream in ("stdout", "stderr"):
        require(row[stream] == app.identity(directory / (stream + ".bin")), str(directory) + " " + stream)
    return (directory / "stdout.bin").read_bytes(), (directory / "stderr.bin").read_bytes()


def artifact(record, path):
    require(record == app.identity(path) and record["bytes"] > 0, str(path) + " artifact identity")


def inventory(rows, keys, expected, label):
    actual = [tuple(row[k] for k in keys) for row in rows]
    require(len(actual) == len(expected) and set(actual) == set(expected), label + " inventory")


def verify_package(output, archive, prefix="test-summary"):
    metadata = json.loads(archive.with_suffix(archive.suffix + ".json").read_bytes())
    schema = ("yavo-test-summary-evidence-package/1" if prefix == "test-summary"
              else "yavo-application-evidence-package/1")
    require(metadata["schema"] == schema
            and metadata["member_prefix"] == prefix
            and metadata["excluded"] == ["empty-caches"]
            and metadata["archive"] == archive.name and metadata["bytes"] == archive.stat().st_size
            and metadata["sha256"] == app.digest(archive), "package metadata")
    expected = {}
    for path in output.rglob("*"):
        rel = path.relative_to(output)
        if "empty-caches" in rel.parts:
            continue
        require(not path.is_symlink() and (path.is_file() or path.is_dir()), "unexpected evidence path")
        expected[prefix + "/" + rel.as_posix()] = path
    seen = set()
    files = dirs = total = 0
    with tarfile.open(archive, "r:gz") as container:
        for member in container:
            require(member.name not in seen and member.name in expected, "unexpected or duplicate tar member")
            seen.add(member.name)
            path = expected[member.name]
            if member.isdir():
                require(path.is_dir(), "tar directory identity")
                dirs += 1
            else:
                require(member.isfile() and path.is_file() and member.size == path.stat().st_size,
                        "tar regular file identity")
                with container.extractfile(member) as stream, path.open("rb") as source:
                    while True:
                        block = stream.read(1024 * 1024)
                        require(block == source.read(1024 * 1024), "tar payload differs: " + repr(member.name))
                        if not block:
                            break
                files += 1
                total += member.size
    require(seen == set(expected) and (files, dirs, total) ==
            (metadata["files"], metadata["directories"], metadata["payload_bytes"]), "package inventory")
    return {"sha256": metadata["sha256"], "files": files, "directories": dirs, "payload_bytes": total,
            "metadata_sha256": app.digest(archive.with_suffix(archive.suffix + ".json"))}


def verify(output, bootstrap_output, archive):
    bound = app.gate_inputs()
    compiler, upstream, environment = app.frozen_producer(bootstrap_output, bound)
    zig, version, lock = app.locked_zig()
    require(str(zig) == upstream["zig"]["path"] and app.digest(zig) == upstream["zig"]["sha256"],
            "qualified Zig")
    receipt_path = output / "receipt.json"
    raw = receipt_path.read_bytes()
    report = json.loads(raw)
    require(report["schema"] == "yavo-test-summary-acceptance/1"
            and report["status"] == "passed" and report["reference_mode"] == "frozen-fixtures"
            and report["producer"] == "stage1" and report["bootstrap_receipt_sha256"] == upstream["receipt_sha256"]
            and report["source_free_before"] == report["source_free_after"] == environment, "producer and environment")
    require(report["compiler"] == app.identity(compiler) and report["runtime"] == app.identity(app.ROOT / "compiler/runtime/yavo_rt.h"),
            "compiler and runtime")
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and (work / "receipt.json").read_bytes() == raw, "current attempt receipt")
    cases, _, review = app.frozen_oracle()
    historical = app.historical_stderr(cases)
    omitted = [{"id": c["id"], "platforms": c["platforms"]} for c in cases
               if os.name not in c.get("platforms", [os.name])]
    cases = [c for c in cases if os.name in c.get("platforms", [os.name])]
    require(report["oracle_review"] == review and report["not_applicable"] == omitted
            and report["applicable_scenarios"] == len(cases) and cases, "frozen scenario review")
    toolchain = report["toolchain"]
    require(toolchain["executable"] == app.identity(zig) and toolchain["version"] == version
            and toolchain["locked_archive"] == lock
            and toolchain["lock"] == app.identity(app.ROOT / "compiler/toolchain.lock"), "toolchain identity")
    stdout, _ = raw_command(work / "zig-version", toolchain["version_command"], [zig, "version"], app.ROOT, {}, 0)
    require(stdout.decode().strip() == version, "locked version output")
    sources = {name: (app.APP / name).read_bytes() for name in app.MODULES}
    require(report["application_sources"] == {name: {"bytes": len(data), "sha256": app.sha(data)}
                                               for name, data in sources.items()}, "source inventory")
    require([row["id"] for row in report["builds"]] == [label for label, _ in app.BUILD_MODES], "build inventory")
    binaries, overrides = {}, {}
    basename = "yavo-test-summary" + (".exe" if os.name == "nt" else "")
    for (label, release), row in zip(app.BUILD_MODES, report["builds"]):
        directory = work / label
        binary, emitted = directory / basename, directory / "program.c"
        artifact(row["binary"], binary)
        artifact(row["generated_c"], emitted)
        require(row["mode"] == ("release" if release else "debug") and row["passed"] is True
                and row["initial_cache_state"] == "all four directories newly created and empty"
                and row["temporary_root_empty_after_build"] is True
                and not any((directory / "empty-caches/temporary").iterdir()), label + " build isolation")
        require(set(row["source_snapshot"]) == set(sources), label + " source snapshot")
        for name, data in sources.items():
            path = directory / "src" / name
            require(path.read_bytes() == data and row["source_snapshot"][name] == app.identity(path), label + " source copy")
        argv = [compiler, "build", "src/main.yv", "-o", basename, "--emit-c", "program.c"]
        if release:
            argv.append("--release")
        overrides[label] = app.build_overrides(directory)
        raw_command(directory / "build-command", row["command"], argv, directory, overrides[label], 0)
        binaries[label] = binary
    for name in (basename, "program.c"):
        require(app.digest(work / "release-a" / name) == app.digest(work / "release-b" / name), "independent Release " + name)
    cleanup = report["cleanup_validation"]
    directory = work / "cleanup-checked"
    inputs = directory / "build"
    generated = work / "release-a/program.c"
    original = {"yavo_rt.h": app.ROOT / "compiler/runtime/yavo_rt.h", "program.c": generated,
                **{name: app.TESTS / name for name in ("exit_check.h", "cleanup_clean.c", "cleanup_leak.c")}}
    require(set(cleanup["copied_inputs"]) == set(original)
            and cleanup["shim"] == app.identity(inputs / "exit_check.h")
            and cleanup["runtime"] == app.identity(inputs / "yavo_rt.h")
            and cleanup["original_generated_c"] == app.identity(generated), "cleanup inputs")
    for name, source in original.items():
        copy = inputs / name
        require(source.read_bytes() == copy.read_bytes() and cleanup["copied_inputs"][name] ==
                {"original": app.identity(source), "compiled_copy": app.identity(copy)}, "cleanup copy " + name)
    flags = app.cleanup_flags(zig, inputs)
    overrides["cleanup-checked"] = overrides["release-a"]
    require([row["id"] for row in cleanup["probes"]] == ["clean", "leak"], "cleanup probe inventory")
    for row, (label, code) in zip(cleanup["probes"], (("clean", 2), ("leak", 102))):
        binary = directory / (label + (".exe" if os.name == "nt" else ""))
        source = inputs / ("cleanup_" + label + ".c")
        artifact(row["binary"], binary)
        require(row["source"] == app.identity(source) and row["expected_exit"] == code and row["passed"] is True,
                label + " control identity")
        raw_command(directory / (label + "-build"), row["build"], [*flags, source, "-o", binary], directory,
                    overrides["release-a"], 0)
        out, err = raw_command(directory / (label + "-run"), row["run"], [binary], directory, overrides["release-a"], code)
        require(out == b"" and (err == b"" if label == "clean" else
                b"yavo alloc-check: 1 heap block(s) still alive at exit" in err), label + " cleanup control")
    binary = directory / basename
    artifact(cleanup["binary"], binary)
    raw_command(directory / "application-build", cleanup["application_build"], [*flags, inputs / "program.c", "-o", binary],
                directory, overrides["release-a"], 0)
    binaries["cleanup-checked"] = binary
    by_id = {c["id"]: c for c in cases}
    inventory(report["runs"], ("build", "id"), [(mode, name) for mode in app.RUN_MODES for name in by_id], "scenario")
    signatures = {}
    for row in report["runs"]:
        mode, name = row["build"], row["id"]
        case = by_id[name]
        argv, contents, wanted = app.load_case(case)
        place = work / mode / "cases" / name
        require(row["input_files"] == app.input_snapshot(case, place, contents)
                and row["expected"] == wanted and row["group"] == case.get("group", name)
                and json.loads((place / "expected.json").read_bytes()) == wanted, name + " input and expectation")
        out, err = raw_command(place / "command", row["command"], [binaries[mode], *argv], place, overrides[mode], wanted["exit"])
        expected = app.expected_stdout(wanted)
        require(out == expected == (place / "expected-stdout.bin").read_bytes()
                and row["expected_stdout_sha256"] == app.sha(expected)
                and app.stderr_matches(err, wanted) and app.sha(err) == historical[name], name + " frozen output")
        require(row["passed"] is True and all(v is True for v in row["checks"].values()), name + " recorded checks")
        signatures.setdefault(name, []).append((row["command"]["exit_code"], app.sha(out), app.sha(err)))
    require(all(len(set(values)) == 1 and len(values) == 3 for values in signatures.values()), "three-artifact behavior agreement")
    require(report["passed"] == report["application_executions"] == 3 * len(cases) and report["failed"] == 0
            and report["build_attempts"] == 3 and report["supplementary_compile_commands"] == 3
            and report["normal_application_executions"] == 2 * len(cases)
            and report["supplementary_cleanup_executions"] == len(cases)
            and cleanup["status"] == "passed", "execution totals")
    inventory(report["checks"], ("id",), [(name,) for name in (
        "independent_release_generated_c", "independent_release_binary", "inputs_unchanged", "complete_application_inventory")], "gate check")
    require(all(row["passed"] is True for row in report["checks"]), "recorded gate checks")
    require(all(report["input_identities"].get(p) == h for p, h in bound.items())
            and all(app.digest(Path(p)) == h for p, h in report["input_identities"].items()), "bound inputs")
    package = verify_package(output, archive)
    return {"bootstrap_receipt_sha256": upstream["receipt_sha256"], "application_receipt_sha256": app.sha(raw),
            "producer": "stage1", "compiler_sha256": app.digest(compiler), "scenarios": len(cases),
            "executions": 3 * len(cases), "builds": 3, "cleanup_controls": 2, "package": package}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--application-output", type=Path, default=app.ROOT / "compiler/target/ci/test-summary")
    parser.add_argument("--archive", type=Path, default=app.ROOT / "compiler/target/ci/test-summary.tar.gz")
    args = parser.parse_args()
    output, archive = args.application_output.resolve(), args.archive.resolve()
    report = {"schema": "yavo-test-summary-verification/1", "status": "failed"}
    try:
        report.update(verify(output, args.bootstrap_output.resolve(), archive), status="passed")
    except (KeyError, OSError, ValueError, RuntimeError, TypeError, tarfile.TarError) as error:
        report["error"] = str(error)
    app.save(archive.with_suffix(archive.suffix + ".verification.json"), report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

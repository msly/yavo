#!/usr/bin/env python3
"""Pure, independently repeatable replay of runtime retirement raw evidence."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import csv_receipt
import csv_sanitize
import csv_support as support
import runtime_retirement as gate
from test_summary_receipt import verify_package


def require(condition, detail):
    if not condition:
        raise ValueError("runtime retirement evidence: " + detail)


def artifact(record, path):
    csv_receipt.artifact(support, record, path)


def tree_completed(record, platform):
    tree = record.get("process_tree", {})
    require(tree.get("complete") is True and tree.get("termination_requested") is False
            and tree.get("leader_exited_before_cleanup") is True, "process tree completion")
    if platform == "win32":
        require(tree.get("kind") == "win32-job" and tree.get("created_suspended") is True
                and tree.get("attached_before_resume") is True and tree.get("breakaway_allowed") is False
                and tree.get("kill_on_job_close") is True
                and tree.get("after_cleanup", {}).get("active_processes") == 0, "Windows Job completion")
    else:
        require(tree.get("kind") == "posix-session-process-group"
                and tree.get("leader_pid_reserved_until_cleanup") is True
                and type(tree.get("group_id")) is int and tree["group_id"] > 0
                and isinstance(tree.get("after_cleanup"), list)
                and all(item["state"][:1] in ("Z", "X") for item in tree["after_cleanup"]),
                "owned process group completion")


def command(row, logs, argv, cwd, env, code, platform, observed, scenario=None, *, timeout=None):
    observed.add(logs / "command.json")
    out, err = csv_receipt.command(support, row, logs, argv, cwd, env, code)
    if timeout is not None:
        require(type(row.get("timeout_seconds")) in (int, float) and row["timeout_seconds"] == timeout,
                "native backend build deadline")
    tree_completed(row, platform)
    stdin = gate.input_bytes(scenario) if scenario is not None else None
    if stdin is None:
        require(row["stdin"] == {"kind": "devnull"} and not (logs / "stdin.bin").exists(), "devnull stdin")
    else:
        artifact(row["stdin"], logs / "stdin.bin")
        require((logs / "stdin.bin").read_bytes() == stdin, "frozen stdin bytes")
    wanted = gate.expected_redirections(scenario) if scenario is not None else {}
    support.validate_output_redirections(row, wanted)
    for name, kind in wanted.items():
        if kind == "read-only":
            path = logs / (name + "-read-only.bin")
            fixture = row["output_redirections"][name]
            artifact(fixture["fixture"], path)
            require(fixture["fixture_before"] == fixture["fixture"]
                    and path.read_bytes() == b"read-only output fixture\n", "actual read-only descriptor fixture")
    return out, err


def verify(output, bootstrap_output=None, archive=None, allow_preflight=False):
    output = Path(output).resolve()
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    require(report["schema"] == gate.SCHEMA and report["status"] == "passed"
            and report["platform"] == sys.platform and report["boundaries"] == gate.BOUNDARIES
            and report["freeze_sha256"] == gate.FREEZE_SHA256
            and report["changed_inputs"] == [], "successful frozen report")
    formal = report.get("formal") is True
    require(formal or allow_preflight, "development preflight cannot qualify retirement")
    require(report["reference_mode"] == ("frozen-fixtures" if formal else "development-preflight")
            and type(report["formal"]) is bool, "reference mode")
    require(formal or bootstrap_output is None, "a Full bootstrap cannot upgrade a preflight receipt")
    bound = {}
    freeze, programs = gate.initial_inputs(bound)
    preflight = None if formal else [row["artifact"]["path"] for row in report["compilers"]]
    producers, upstream, environment = gate.qualified_producers(bootstrap_output, bound, preflight)
    require(report["bootstrap"] == upstream and report["source_free_before"] == report["source_free_after"] == environment,
            "qualified bootstrap and source-free environment")
    require(report["compilers"] == [{"role": role, "artifact": support.identity(path)} for role, path in producers],
            "both producer identities")
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and (work / "receipt.json").read_bytes() == raw, "current attempt binding")
    require(not any(path.is_symlink() for path in work.rglob("*")), "symlink in raw evidence")
    plan = gate.matrix(programs, report["platform"], report["sanitizers"])
    require(report["not_applicable"] == [{"id": p["id"], "platforms": p["platforms"]}
                                        for p in programs if sys.platform not in p["platforms"]], "platform exclusions")
    inputs = work / "inputs"
    copied = {name: (gate.FIXTURES / name).read_bytes() for name in ("freeze.json", *freeze["files"])}
    copied["yavo_rt.h"] = (gate.ROOT / "compiler/runtime/yavo_rt.h").read_bytes()
    copied["records.bin"] = gate.records_fixture()[0]
    copied["records-expected.json"] = (json.dumps(gate.records_fixture()[1], ensure_ascii=False) + "\n").encode("utf-8")
    require(report["copied_inputs"] == [support.identity(inputs / name) for name in sorted(copied)], "copied input inventory")
    for name, data in copied.items():
        require((inputs / name).read_bytes() == data, "frozen copied bytes " + name)
    observed = set()
    zig, version, archive_sha = support.locked_zig()
    require(report["zig"]["artifact"] == gate.bind(bound, zig) and report["zig"]["version"] == version
            and report["zig"]["locked_archive_sha256"] == archive_sha, "locked Zig identity")
    if formal:
        require(str(zig) == upstream["zig"]["path"] and support.digest(zig) == upstream["zig"]["sha256"], "qualified Zig")
    out, err = command(report["zig"]["version_command"], work / "tools/zig-version", [zig, "version"],
                       work, gate.BASE_ENV, 0, sys.platform, observed)
    require(out.strip().decode("utf-8") == version and err == b"", "locked Zig version output")
    gcc = None
    if report["sanitizers"] == "required":
        gcc = Path(report["gcc"]["artifact"]["path"])
        require(report["gcc"]["artifact"] == gate.bind(bound, gcc)
                and report["gcc"]["flags"] == csv_sanitize.FLAGS, "external GCC and complete instrumentation")
        out, err = command(report["gcc"]["version_command"], work / "tools/gcc-version", [gcc, "--version"],
                           work, gate.BASE_ENV, 0, sys.platform, observed)
        require(b"gcc" in out.lower() and err == b"", "external compiler version")
        libraries = report["gcc"]["libraries"]
        require([row["name"] for row in libraries] == list(gate.LIBRARIES), "sanitizer library inventory")
        for row in libraries:
            name = row["name"]
            out, err = command(row["command"], work / "tools" / name, [gcc, "-print-file-name=" + name],
                               work, gate.BASE_ENV, 0, sys.platform, observed)
            path = Path(out.decode("utf-8").strip()).resolve()
            require(err == b"" and row["artifact"] == gate.bind(bound, path), "linked sanitizer library " + name)
        control_source, binary = inputs / "sanitizer-control.c", work / "sanitizer-control"
        require(control_source.read_bytes() == csv_sanitize.CONTROL.encode("utf-8"), "capability control source")
        artifact(report["control_build"]["source"], control_source)
        artifact(report["control_build"]["binary"], binary)
        command(report["control_build"]["command"], work / "controls/build",
                [gcc, *csv_sanitize.FLAGS, control_source, "-o", binary], work, gate.SAN_ENV, 0, sys.platform, observed)
        require([row["id"] for row in report["controls"]] == ["clean", "address", "undefined"], "three capability controls")
        for row, args in zip(report["controls"], ([], ["a"], ["u"])):
            out, err = command(row["command"], work / "controls" / row["id"], [binary, *args], work, gate.SAN_ENV,
                               row["command"]["exit_code"], sys.platform, observed)
            require(row["passed"] is True, "control summary")
            gate.control_matches(row["id"], row["command"], out, err)
    else:
        require(report["controls"] == [] and "gcc" not in report and "control_build" not in report,
                "disabled sanitizer inventory")
    expected_emissions = [(p, role, compiler) for p in programs
                          if p["language"] == "yavo" and sys.platform in p["platforms"] for role, compiler in producers]
    require([(row["program"], row["frontend"]) for row in report["emissions"]] ==
            [(p["id"], role) for p, role, _ in expected_emissions], "C emission inventory")
    emitted = {}
    for row, (program, role, compiler) in zip(report["emissions"], expected_emissions):
        source = inputs / program["file"]
        generated = work / "emitted" / program["id"] / (role + ".c")
        artifact(row["c"], generated)
        require(generated.stat().st_size > 0, "empty generated C")
        require(row["source_argument"] == gate.source_argument(source), "frozen source argument spelling")
        out, err = command(row["command"], work / "emissions" / program["id"] / role,
                           gate.emission_arguments(compiler, source, generated), work, {**gate.BASE_ENV, "PATH": ""},
                           0, sys.platform, observed)
        require(out == err == b"", "C emission streams")
        emitted[(program["id"], role)] = generated
        if role == "stage2":
            require(emitted[(program["id"], "stage1")].read_bytes() == generated.read_bytes(), "both C producer bytes")
    expected_builds = [gate.run_key(p, role, mode) for p, role, mode in plan]
    require([row["id"] for row in report["builds"]] == expected_builds, "complete build matrix")
    expected_runs = [gate.run_key(p, role, mode) + "/" + scenario["id"]
                     for p, role, mode in plan for scenario in p["scenarios"]]
    require([row["id"] for row in report["runs"]] == expected_runs, "complete execution matrix")
    cursor = 0
    for build, (program, role, mode) in zip(report["builds"], plan):
        key = gate.run_key(program, role, mode)
        require((build["program"], build["frontend"], build["mode"]) == (program["id"], role, mode), "build role")
        source = inputs / program["file"]
        c_file = emitted[(program["id"], role)] if program["language"] == "yavo" else source
        binary = work / "products" / key / ("probe.exe" if sys.platform == "win32" else "probe")
        artifact(build["binary"], binary)
        env = gate.SAN_ENV if mode == "asan-ubsan" else gate.BASE_ENV
        compiler = gcc if mode == "asan-ubsan" else zig
        command(build["command"], work / "builds" / key,
                gate.compile_arguments(compiler, c_file, binary, inputs, mode), work, env, 0, sys.platform, observed,
                timeout=support.backend_build_timeout(report["platform"], 180))
        for scenario in program["scenarios"]:
            row = report["runs"][cursor]
            cursor += 1
            out, err = command(row["command"], work / "runs" / key / scenario["id"],
                               [binary, *scenario["args"]], work, env, scenario["oracle"]["exit"],
                               sys.platform, observed, scenario)
            require(row["passed"] is True, "execution summary")
            gate.output_matches(scenario, source, row["command"], out, err)
    require(set(work.rglob("command.json")) == observed, "all raw command logs inventoried")
    require(set(path.name for path in inputs.iterdir()) == set(copied) |
            ({"sanitizer-control.c"} if gcc else set()), "input file inventory")
    counts = {"native": sum(len(p["scenarios"]) for p, _, mode in plan if mode != "asan-ubsan"),
              "sanitizer": sum(len(p["scenarios"]) for p, _, mode in plan if mode == "asan-ubsan"),
              "controls": 3 if gcc else 0, "emissions": len(expected_emissions), "builds": len(plan)}
    require(report["counts"] == counts, "derived counts")
    require(report["inputs"] == dict(sorted(bound.items())), "complete bound input inventory")
    for name, wanted in bound.items():
        require(support.digest(Path(name)) == wanted, "unchanged bound input " + name)
    package = verify_package(output, Path(archive).resolve(), prefix="runtime-retirement") if archive else None
    return {"schema": "yavo-runtime-retirement-verification/1", "status": "passed", "formal": formal,
            "reference_mode": report["reference_mode"],
            "runtime_receipt_sha256": support.sha(raw), "freeze_sha256": gate.FREEZE_SHA256,
            "bootstrap_receipt_sha256": upstream["receipt_sha256"] if upstream else None,
            "counts": counts, "raw_commands": len(observed), "package": package}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--allow-preflight", action="store_true")
    args = parser.parse_args()
    witness = (args.archive.with_suffix(args.archive.suffix + ".verification.json") if args.archive else
               args.output.with_suffix(args.output.suffix + ".verification.json"))
    witness.unlink(missing_ok=True)
    try:
        result = verify(args.output, args.bootstrap_output, args.archive, args.allow_preflight)
    except (ValueError, KeyError, OSError, UnicodeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    support.save(witness, result)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

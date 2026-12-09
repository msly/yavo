#!/usr/bin/env python3
"""Replay independent data CLI evidence against frozen oracles and both compiler stages."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tarfile

sys.dont_write_bytecode = True
import csv_check
import dep_support
from test_summary_receipt import verify_package


def require(ok, detail):
    if not ok:
        raise ValueError("independent data CLI evidence: " + detail)


def artifact(support, record, path):
    require(path.is_file() and not path.is_symlink() and record == support.identity(path),
            "artifact identity " + str(path))


def command(support, record, logs, argv, cwd, env, code):
    require(record == json.loads((logs / "command.json").read_bytes()), "raw command " + str(logs))
    require(record["argv"] == list(map(str, argv)) and record["cwd"] == str(cwd)
            and record["environment"] == env and record["exit_code"] == code
            and type(record["exit_code"]) is int and record["timed_out"] is False
            and record["launch_error"] is None, "command invocation " + str(logs))
    for name in ("stdout", "stderr"):
        artifact(support, record[name], logs / (name + ".bin"))
    return (logs / "stdout.bin").read_bytes(), (logs / "stderr.bin").read_bytes()


def cache_env(directory, enabled):
    result = {"YAVO_ALLOC_CHECK": "1", "YAVO_CACHE_DIR": str(directory / "caches/yavo"),
              "ZIG_GLOBAL_CACHE_DIR": str(directory / "caches/zig-global"),
              "ZIG_LOCAL_CACHE_DIR": str(directory / "caches/zig-local"),
              **{key: str(directory / "caches/temporary") for key in ("TMPDIR", "TMP", "TEMP")}}
    result.update(YAVO_CACHE_TRACE="1") if enabled else result.update(YAVO_NO_CACHE="1", YAVO_NO_PCH="1")
    return result


def verify_fixture_archive(support, work, record, files, directories):
    path = work / "fixture-inputs.tar.gz"
    artifact(support, record["artifact"], path)
    require(record["verified"] is True and record["original_paths_removed"] is True
            and record["regular_files"] == len(files), "fixture archive counts")
    seen = set()
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            target = work / member.name
            require(target.is_relative_to(work) and target.resolve() == target and target != work
                    and not target.exists() and target not in seen, "fixture member identity")
            seen.add(target)
            if member.isdir():
                require(target in directories, "unexpected fixture directory")
            else:
                require(member.isfile() and target in files, "unexpected fixture file")
                with archive.extractfile(member) as source:
                    require(source.read() == files[target], "fixture bytes")
    require(seen == set(files) | directories, "complete fixture member inventory")


def verify_case(app, case, row, directory, absolute, binary, env, historical, files, directories, work):
    support = app.support
    args, contents, stdin, wanted = support.load_case(case, absolute)
    cwd, logs = directory / "inputs", directory / "command"
    out, err = command(support, row["command"], logs, [binary, *args], cwd, env, wanted["exit"])
    require(row["id"] == case["id"] and row["expected"] == wanted and row["passed"] is True
            and all(value is True for value in row["checks"].values())
            and out == support.expected_stdout(wanted) and support.stderr_matches(err, wanted)
            and support.sha(err) == historical[case["id"]], "frozen outputs " + case["id"])
    input_record = row["command"]["stdin"]
    if case.get("stdin_error") == "win32-pipe-write-end":
        require(input_record == {"kind": "win32-pipe-write-end", "api": "ReadFile", "reader_kept_open": True,
                                 "expected_error": 5, "native_precondition": {"success": False, "bytes_read": 0, "error": 5}},
                "unreadable Windows pipe")
    elif case.get("stdin_error"):
        require(input_record == {"path": str(logs / "stdin-directory"), "kind": "directory-read-error"},
                "unreadable POSIX stdin")
    else:
        artifact(support, input_record, logs / "stdin.bin")
        require((logs / "stdin.bin").read_bytes() == stdin, "stdin bytes")
    expected = []
    directories.add(cwd)
    for item in case["files"]:
        spelling = support._spelling(item["path"], absolute)
        root = absolute if item["path"].startswith("@abs:") else cwd
        path = (root / spelling).resolve()
        require(path.is_relative_to(root) and path.is_relative_to(work), "fixture root")
        data = contents[spelling]
        if data is None:
            expected.append({"path": str(path), "kind": "directory"})
            directories.add(path)
        else:
            require(path not in files or files[path] == data, "shared fixture changed")
            files[path] = data
            expected.append({"path": str(path), "bytes": len(data), "sha256": support.sha(data)})
        parent = path.parent
        # For shared absolute inputs include the common archive root.
        stop = absolute.parent if root == absolute else cwd
        while parent.is_relative_to(stop):
            directories.add(parent)
            if parent == stop:
                break
            parent = parent.parent
    require(row["input_files"] == expected, "fixture inventory " + case["id"])
    return wanted["exit"], out, err


def verify_timings(app, work, rows, compiler):
    support = app.support
    require([r["mode"] for r in rows] == ["debug", "release"], "timing mode inventory")
    for row in rows:
        mode = row["mode"]
        place = work / ("timing-" + mode + " space-目录")
        phases = row["measurements"]
        require(row["status"] == "passed" and [p["phase"] for p in phases] == ["cold", "unchanged", "edited"],
                "timing phase inventory")
        keys = []
        env = cache_env(place, True)
        require(not (place / "caches").exists(), "transient timing cache retained")
        for phase, classification in zip(phases, ("miss", "hit", "miss")):
            name = phase["phase"]
            c_name = "program.c" if name == "cold" else "program-" + name + ".c"
            source = {f: (app.APP / f).read_bytes() for f in app.MODULES}
            if name == "edited":
                source["main.yv"] = app.EDIT_PREFIX + source["main.yv"]
            require(phase["source_sha256"] == {f: support.sha(data) for f, data in source.items()},
                    "timing source identity")
            if name == "edited":
                require(all((place / "src" / f).read_bytes() == data for f, data in source.items()), "final edit bytes")
            _, err = command(support, phase["command"], place / name / "command",
                             app.build_argv(compiler, mode, c_name), place, env, 0)
            traces = re.findall(rb"^yavo: build cache (hit|miss) ([0-9a-f]{64})$", err, re.MULTILINE)
            require(len(traces) == 1 and traces[0][0].decode() == classification
                    and traces[0][1].decode() == phase["cache_key"]
                    and phase["cache_classification"] == classification and phase["passed"] is True
                    and all(v is True for v in phase["checks"].values()), "cache trace " + name)
            keys.append(phase["cache_key"])
            require(isinstance(phase["output_identity_after"], list) and len(phase["output_identity_after"]) == 6,
                    "output identity stamp")
            if name == "cold":
                require(phase["output_identity_before"] is None, "cold output existed")
            else:
                previous = phases[0] if name == "unchanged" else phases[1]
                require(phase["output_identity_before"] == previous["output_identity_after"], "prior output identity")
            if name == "unchanged":
                require(phase["output_identity_before"] == phase["output_identity_after"], "hit replaced binary")
            snapshot = place / name / "artifacts"
            artifact(support, phase["binary"], snapshot / app.BASENAME)
            artifact(support, phase["generated_c"], snapshot / c_name)
            marker_dir = place / name / "memo-records"
            expected_memo = phase["binary"]["sha256"]
            if os.name == "nt" and mode == "debug":
                symbols = marker_dir / Path(app.BASENAME).with_suffix(".pdb").name
                artifact(support, phase["debug_symbols"], symbols)
                expected_memo += "\n" + support.digest(symbols)
            memos = phase["memo_snapshots"]
            require(bool(memos), "missing preserved memo record")
            matches = False
            for memo in memos:
                marker = marker_dir / Path(memo["path"]).name
                artifact(support, memo, marker)
                require(marker.name.startswith("selfhost-output-v1-" + keys[-1] + "-")
                        and marker.name.endswith(".memo"), "memo key identity")
                matches |= marker.read_bytes() == expected_memo.encode("ascii")
            require(matches, "memo does not bind actual output bytes")
            require(support.digest(place / c_name) == phase["generated_c"]["sha256"], "preserved C export")
            out, err = command(support, phase["smoke"], place / name / "smoke",
                               [place / app.BASENAME, "--help"], place, env, 0)
            require(out == support.USAGE.encode() and not err, "cache smoke")
        require(keys[0] == keys[1] != keys[2] and phases[0]["binary"]["sha256"] == phases[1]["binary"]["sha256"]
                and phases[0]["generated_c"]["sha256"] == phases[1]["generated_c"]["sha256"]
                and phases[0]["generated_c"]["sha256"] != phases[2]["generated_c"]["sha256"]
                and support.digest(place / app.BASENAME) == phases[2]["binary"]["sha256"], "memo output identity")


def verify(app, output, bootstrap_output, archive):
    support = app.support
    bound = support.input_identities()
    stages, upstream, environment = app.qualified_producers(bootstrap_output, bound)
    compiler = stages["stage2"]
    receipt = output / "receipt.json"
    report = json.loads(receipt.read_bytes())
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and (work / "receipt.json").read_bytes() == receipt.read_bytes(), "current attempt")
    require(report["schema"] == app.SCHEMA and report["status"] == "passed" and report["formal"] is True
            and report["reference_mode"] == "frozen-fixtures" and report["producer"] == "stage2"
            and report["bootstrap_receipt_sha256"] == upstream["receipt_sha256"]
            and report["source_free_before"] == report["source_free_after"] == environment
            and report["producers"] == {name: support.identity(path) for name, path in stages.items()}
            and report["compiler"] == support.identity(compiler), "qualified producers")
    require(all(support.digest(p) == h for p, h in report["input_identities"].items())
            and all(report["input_identities"].get(p) == h for p, h in bound.items()), "bound input hashes")
    cases, _, oracle = support.frozen_oracle()
    historical = app.frozen.stderr_digests(app.APP_SLUG, cases)
    omitted = [{"id": c["id"], "platforms": c["platforms"], "status": "not_applicable", "passed": None}
               for c in cases if os.name not in c.get("platforms", [os.name])]
    cases = [c for c in cases if os.name in c.get("platforms", [os.name])]
    require(report["oracle_review"] == oracle and report["not_applicable"] == omitted
            and report["applicable_scenarios"] == len(cases), "oracle and platform inventory")
    zig, version, lock = support.locked_zig()
    require(report["toolchain"]["executable"] == support.identity(zig)
            and report["toolchain"]["version"] == version and report["toolchain"]["locked_archive"] == lock
            and upstream["zig"]["sha256"] == support.digest(zig), "Zig identity")
    labels = ["debug", "release-a", "release-b"]
    require([r["id"] for r in report["builds"]] == labels, "native build inventory")
    binaries, environments = {}, {}
    for label, row in zip(labels, report["builds"]):
        place = work / (label + " space-目录")
        mode = "debug" if label == "debug" else "release"
        env = cache_env(place, False)
        environments[label] = env
        require(row["mode"] == mode and row["passed"] is True and set(row["source_snapshot"]) == set(app.MODULES)
                and not (place / "caches").exists(), "native build mode or cache")
        for name in app.MODULES:
            p = place / "src" / name
            artifact(support, row["source_snapshot"][name], p)
            require(p.read_bytes() == (app.APP / name).read_bytes(), "native source snapshot")
        command(support, row["command"], place / "command", app.build_argv(compiler, mode), place, env, 0)
        binaries[label] = place / app.BASENAME
        artifact(support, row["binary"], binaries[label])
        artifact(support, row["generated_c"], place / "program.c")
    for field in ("binary", "generated_c"):
        require(report["builds"][1][field]["sha256"] == report["builds"][2][field]["sha256"], "release reproducibility")
    cleanup = report["cleanup_validation"]
    place = work / "cleanup-checked"
    inputs = place / "inputs"
    originals = {"program.c": binaries["release-a"].parent / "program.c",
                 "yavo_rt.h": app.ROOT / "compiler/runtime/yavo_rt.h",
                 **{n: support.CONTROLS / n for n in ("exit_check.h", "cleanup_clean.c", "cleanup_leak.c")}}
    require(cleanup["status"] == "passed" and set(cleanup["inputs"]) == set(originals)
            and [r["id"] for r in cleanup["controls"]] == ["clean", "leak"], "cleanup inventory")
    for name, original in originals.items():
        artifact(support, cleanup["inputs"][name]["original"], original)
        artifact(support, cleanup["inputs"][name]["compiled_copy"], inputs / name)
        require(original.read_bytes() == (inputs / name).read_bytes(), "cleanup copy")
    flags = [zig, "cc", "-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s",
             "-I", inputs, "-include", inputs / "exit_check.h"]
    env = environments["release-a"]
    for row, code in zip(cleanup["controls"], (2, 102)):
        name = row["id"]
        binary = place / (name + app.EXE)
        command(support, row["build"], place / (name + "-build"),
                [*flags, inputs / ("cleanup_" + name + ".c"), "-o", binary], place, env, 0)
        artifact(support, row["binary"], binary)
        out, err = command(support, row["run"], place / (name + "-run"), [binary], place, env, code)
        require(row["passed"] is True and row["expected_exit"] == code and not out
                and (not err if code == 2 else b"1 heap block(s) still alive at exit" in err), "cleanup control")
    binary = place / app.BASENAME
    command(support, cleanup["application_build"], place / "application-build",
            [*flags, inputs / "program.c", "-o", binary], place, env, 0)
    artifact(support, cleanup["binary"], binary)
    binaries["cleanup-checked"], environments["cleanup-checked"] = binary, env
    files, directories = {}, set()
    absolute = work / "absolute-fixtures space-目录"
    roles = ["debug", "release-a", "cleanup-checked"]
    require([(r["build"], r["id"]) for r in report["runs"]] == [(k, c["id"]) for k in roles for c in cases]
            and report["application_executions"] == report["passed"] == 3 * len(cases)
            and report["failed"] == 0, "native execution inventory")
    signatures = {}
    for role in roles:
        for case, row in zip(cases, [r for r in report["runs"] if r["build"] == role]):
            sig = verify_case(app, case, row, work / "runs" / role / case["id"], absolute / case["id"],
                              binaries[role], environments[role], historical, files, directories, work)
            if role == "debug":
                signatures[case["id"]] = sig
            else:
                require(signatures[case["id"]] == sig, "native cross-product outputs")
    verify_timings(app, work, report["timings"], compiler)
    sanitizer_count = verify_sanitizers(app, report["sanitizers"], stages, work, cases, absolute, historical,
                                        files, directories, signatures)
    require(report["sanitizer_application_executions"] == sanitizer_count, "sanitizer totals")
    verify_fixture_archive(support, work, report["fixture_archive"], files, directories)
    package = verify_package(output, archive, prefix=app.APP_SLUG)
    return {"schema": "yavo-independent-data-cli-verification/1", "status": "passed",
            "application": app.APP_SLUG, "producer": "stage2", "bootstrap_receipt_sha256": upstream["receipt_sha256"],
            "application_receipt_sha256": support.digest(receipt), "native_executions": 3 * len(cases),
            "sanitizer_executions": sanitizer_count, "cache_builds": 6, "package": package}


def verify_sanitizers(app, report, stages, work, cases, absolute, historical, files, directories, signatures):
    if sys.platform != "linux":
        require(report["status"] == "not_applicable" and report["mode"] == "off"
                and not report["builds"] and not report["runs"], "non-Linux sanitizer scope")
        return 0
    support, sanitizer = app.support, app.sanitizer
    place = work / "sanitizers"
    env = {"ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:abort_on_error=0",
           "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "LC_ALL": "C"}
    require(report["status"] == "passed" and report["passed"] is True and report["mode"] == "required"
            and report["environment_overrides"] == env and report["flags"] == sanitizer.FLAGS
            and report["producers"] == {k: support.identity(p) for k, p in stages.items()}, "Linux sanitizer producers")
    cc = Path(report["compiler"]["path"])
    require(cc.name.startswith(("gcc", "x86_64-linux-gnu-gcc", "aarch64-linux-gnu-gcc"))
            and all(report["compiler"][k] == v for k, v in support.identity(cc).items()), "GCC identity")
    version, _ = command(support, report["compiler"]["version_command"], place / "commands/gcc-version",
                         [cc, "--version"], place, env, 0)
    require(version.decode("utf-8", "replace").splitlines()[0] == report["compiler"]["version"], "GCC version")
    for library, row in report["compiler"]["runtime_libraries"].items():
        logs = place / "commands" / ("locate-" + library)
        raw = json.loads((logs / "command.json").read_bytes())
        out, _ = command(support, raw, logs, [cc, "-print-file-name=" + library], place, env, raw["exit_code"])
        if row.get("status") == "not_resolved":
            require(row["command"] == raw and (raw["exit_code"] != 0 or not Path(out.decode().strip()).is_file()),
                    "unresolved GCC library")
        else:
            artifact(support, row, Path(out.decode().strip()).resolve())
    require(set(report["compiler"]["runtime_libraries"]) == {"libasan.so", "libubsan.so", "libc.so.6", "libgcc_s.so.1"},
            "GCC library inventory")
    control_source, control = place / "capability.c", place / "capability"
    artifact(support, report["control_source"], control_source)
    require(control_source.read_text() == sanitizer.CONTROL, "capability source")
    command(support, report["control_build"], place / "commands/capability-build",
            [cc, *sanitizer.FLAGS, control_source, "-lm", "-o", control], place, env, 0)
    artifact(support, report["control_binary"], control)
    require([r["id"] for r in report["controls"]] == ["clean", "address", "undefined"], "capability inventory")
    for row, arg, marker in zip(report["controls"], ("", "a", "u"),
                               (b"", b"AddressSanitizer: heap-use-after-free", b"runtime error: signed integer overflow")):
        code = row["command"]["exit_code"]
        out, err = command(support, row["command"], place / "commands" / ("control-" + row["id"]),
                           [control] + ([arg] if arg else []), place, env, code)
        require(row["passed"] is True and ((code == 0 and out == b"9\n" and not err) if not arg else
                                            (code > 0 and marker in err)), "sanitizer control")
    roles = ["stage1", "stage2"]
    require([r["producer"] for r in report["frontend_exports"]] == roles
            and [r["producer"] for r in report["builds"]] == roles
            and [(r["producer"], r["id"]) for r in report["runs"]] == [(k, c["id"]) for k in roles for c in cases],
            "dual sanitizer inventory")
    generated_hashes = []
    for role, emitted, built in zip(roles, report["frontend_exports"], report["builds"]):
        generated = place / (role + ".c")
        artifact(support, emitted["compiler"], stages[role])
        command(support, emitted["command"], place / "commands" / (role + "-emit"),
                [stages[role], "emit-c", app.APP / "main.yv", "-o", generated], app.ROOT, {**env, "PATH": ""}, 0)
        artifact(support, emitted["generated_c"], generated)
        generated_hashes.append(support.digest(generated))
        local = place / role
        source, binary = local / "program.c", local / sanitizer.BASENAME
        artifact(support, built["source"], source)
        require(source.read_bytes() == generated.read_bytes() and built["passed"] is True, "sanitized C copy")
        command(support, built["command"], place / "commands" / (role + "-build"),
                [cc, *sanitizer.FLAGS, "-I", app.ROOT / "compiler/runtime", source, "-lm", "-o", binary], place, env, 0)
        artifact(support, built["binary"], binary)
        for case, row in zip(cases, [r for r in report["runs"] if r["producer"] == role]):
            result = verify_case(app, case, row, local / "cases" / case["id"], absolute / case["id"], binary,
                                 env, historical, files, directories, work)
            require(result == signatures[case["id"]], "sanitized and native observable outputs")
    require(len(set(generated_hashes)) == 1 and report["application_executions"] == 2 * len(cases), "sanitized C equality")
    return 2 * len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application", required=True, choices=("csv-check", "dep-index"))
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    app = csv_check if args.application == "csv-check" else dep_support.create_native()
    output = (args.output or app.DEFAULT_OUTPUT).resolve()
    archive = (args.archive or output.with_suffix(".tar.gz")).resolve()
    witness = archive.with_suffix(archive.suffix + ".verification.json")
    witness.unlink(missing_ok=True)
    try:
        result = verify(app, output, args.bootstrap_output, archive)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        result = {"status": "failed", "error": str(error)}
    app.support.save(witness, result)
    print(json.dumps(result))
    return int(result["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())

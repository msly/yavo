#!/usr/bin/env python3
"""Pure replay of original filesystem/process assertions and portable archive."""
import argparse
import json
from pathlib import Path

import filesystem_retirement as gate
import test_summary_receipt as packaging


def current_attempt(output, report, raw):
    work = Path(report["work"])
    gate.require(work == work.resolve() and work.parent == output.resolve()
                 and work.name.startswith("attempt-") and work.is_dir() and not work.is_symlink(),
                 "current attempt directory")
    mirror = work / "receipt.json"
    gate.require(mirror.is_file() and not mirror.is_symlink() and mirror.read_bytes() == raw,
                 "attempt receipt mirror differs")
    return work


def raw_command(work, label, row, argv, overrides, code=0, diagnostic=None, platform=None):
    directory = work / "commands" / label
    streams = gate.command_evidence(row, directory, directory, argv, gate.ROOT, overrides,
                                    code, platform or gate.sys.platform,
                                    timeout=60 if diagnostic else 300, root=work)
    gate.require(streams[1] == b"", "stderr " + label)
    if diagnostic:
        value = json.loads(streams[0])
        gate.require(diagnostic.encode() in streams[0] and isinstance(value, dict),
                     "original rejection diagnostic " + label)
    else:
        gate.require(streams[0] == b"", "stdout " + label)
    return streams


def verify(output, bootstrap_output, archive=None, allow_development=False):
    output = Path(output).resolve()
    manifest, bound = gate.frozen_inputs()
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    require = gate.require
    require(report["schema"] == gate.SCHEMA and report["manifest_sha256"] == gate.MANIFEST_SHA256
            and report["reference_mode"] == "frozen-fixtures", "frozen receipt contract")
    require(report["host"] == gate.driver.host_key() and report["platform"] == gate.sys.platform, "native host and platform")
    if not allow_development:
        require(report["formal"] is True and report["status"] == "passed" and bootstrap_output is not None,
                "formal replay needs current Full, never a development compiler")
        stages, upstream = gate.driver.bootstrap_drivers(bootstrap_output, bound)
        require("full_fixtures" in upstream and report["bootstrap"] == upstream, "qualified producer")
        actual_environment = gate.core_environment.inspect(gate.ROOT, gate.os.environ, require_source_free=True)
        require(report["source_free_before"] == report["source_free_after"] == actual_environment,
                "source-free actual environment")
    else:
        require(report["formal"] is False and report["status"] == "development-passed", "development status")
        stages = [(r["role"], Path(r["path"])) for r in report["compilers"]]
    require([r for r, _ in stages] == ["stage1", "stage2"], "two frontend roles")
    require(report["compilers"] == [{"role": role, **gate.support.identity(p)} for role, p in stages], "compiler bytes")
    for _, p in stages:
        bound[str(p)] = gate.support.digest(p)
    zig = Path(report["zig"]["path"])
    locked_zig, _version, _lock = gate.support.locked_zig()
    require(zig == locked_zig and report["zig"] == gate.support.identity(zig), "locked Zig identity")
    if not allow_development:
        require(upstream["zig"]["path"] == str(zig) and upstream["zig"]["sha256"] == gate.support.digest(zig), "bootstrap locked Zig")
    bound[str(zig)] = gate.support.digest(zig)
    require(bound == report["inputs"] and all(gate.support.digest(p) == sha for p, sha in bound.items()), "bound execution inputs")
    work = current_attempt(output, report, raw)
    common = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1", "ZIG_GLOBAL_CACHE_DIR": str(work / "empty-caches/global"),
              "ZIG_LOCAL_CACHE_DIR": str(work / "empty-caches/local")}
    builds, rejects, seen = iter(report["builds"]), iter(report["rejects"]), set()
    def command(label, row, argv, overrides, code=0, diagnostic=None):
        require(label not in seen, "duplicate command")
        seen.add(label)
        raw_command(work, label, row, argv, overrides, code, diagnostic, report["platform"])
    def build(label, argv, path):
        row = next(builds)
        require(row["id"] == label and row["binary"] == gate.support.identity(path), "ordered build product " + label)
        command(label, row["command"], argv, common)
    helper = work / "native 汉 space" / ("child" + gate.driver.EXE)
    build("helper", [zig, "cc", *gate.FLAGS["debug"], gate.FIXTURES / "helper.c", "-o", helper,
                     *(["-municode"] if report["platform"] == "win32" else [])], helper)
    expected_runs = [(r, m) for r, _ in stages for m in gate.FLAGS]
    require([(r["role"], r["mode"]) for r in report["runs"]] == expected_runs, "complete four-product scenario matrix")
    counts = []
    run_index = 0
    for role, compiler in stages:
        for row in manifest["inputs"]:
            if "expected_diagnostic" not in row:
                continue
            label = role + "-" + row["file"]
            result = next(rejects)
            require(result["id"] == label, "original signature inventory")
            command(label, result["command"], [compiler, "check", gate.FIXTURES / row["file"], "--json"],
                    {"PATH": "", "YAVO_ALLOC_CHECK": "1"}, 1, row["expected_diagnostic"])
        generated = {}
        for slug in ("exclusive", "system", "concurrent"):
            path = work / (role + "-" + slug + ".c")
            build(role + "-" + slug + "-emit", [compiler, "emit-c", gate.FIXTURES / (slug + ".yv"), "-o", path], path)
            generated[slug] = path
            if role == "stage2":
                require(path.read_bytes() == (work / ("stage1-" + slug + ".c")).read_bytes(), "two frontend C bytes " + slug)
        for mode in gate.FLAGS:
            products = {}
            for slug, source in generated.items():
                binary = work / (role + "-" + mode + "-" + slug + gate.driver.EXE)
                build(role + "-" + mode + "-" + slug, [zig, "cc", *gate.FLAGS[mode], "-I", gate.ROOT / "compiler/runtime", source, "-o", binary], binary)
                products[slug] = binary
            row = report["runs"][run_index]; run_index += 1
            directory = work / (role + "-" + mode)
            require(row["directory"] == str(directory) and row["products"] == {k: gate.support.identity(v) for k, v in products.items()}, "scenario product identity")
            tape = gate.Tape(directory, replay=True, platform=report["platform"])
            count = gate.scenarios(tape, products, helper, report["host"])
            require(row["counts"] == count, "replayed original scenario counts")
            counts.append(count)
    require(list(builds) == [] and list(rejects) == [], "extra build or reject records")
    require({p.name for p in (work / "commands").iterdir()} == seen, "top-level raw command inventory")
    package = packaging.verify_package(output, archive, prefix="filesystem-retirement") if archive else None
    return {"schema": "yavo-filesystem-retirement-verification/1", "status": "development-passed" if allow_development else "passed",
            "formal": report["formal"], "reference_mode": report["reference_mode"],
            "receipt_sha256": gate.support.sha(raw), "bootstrap_receipt_sha256": report.get("bootstrap", {}).get("receipt_sha256"),
            "runs": counts, "native_commands": sum(r["commands"] for r in counts), "builds": len(report["builds"]),
            "signature_rejections": len(report["rejects"]), "package": package,
            "scope": "Pure replay of every original command, byte observation, alias, eight-way race and process-order assertion; no recorded program executed."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--allow-development", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    options = parser.parse_args()
    try:
        report = verify(options.output.resolve(), options.bootstrap_output, options.archive.resolve(), options.allow_development)
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
        report = {"schema": "yavo-filesystem-retirement-verification/1", "status": "failed", "error": str(error)}
    gate.support.save(options.archive.with_suffix(options.archive.suffix + ".verification.json"), report)
    print(json.dumps(report))
    return 0 if report["status"] in ("passed", "development-passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

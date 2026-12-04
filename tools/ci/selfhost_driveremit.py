#!/usr/bin/env python3
"""Check C export, source snapshot identity and exclusive output on native stages."""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as execution
import selfhost_diagnostics as diagnostics
import selfhost_driver as producers

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "selfhost/tests/driveremit82"
OLD = ROOT / "selfhost/tests/diagnostics50"
COUNTS = {"linux": 55, "darwin": 55, "win32": 49}
WRITE_ERROR = b"cannot write output\n"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha_size(data):
    return {"bytes": len(data), "sha256": execution.sha(data)}


def load_contract(bound):
    freeze = json.loads((SUITE / "freeze.json").read_bytes())
    require(freeze["schema"] == "yavo-driveremit82-freeze/1"
            and freeze["independent_expectations"] is True and freeze["counts"] == COUNTS,
            "unexpected freeze")
    producers.bind(bound, SUITE / "freeze.json")
    for relative, expected in freeze["sha256"].items():
        path = (ROOT / relative).resolve()
        require(path.is_relative_to(ROOT) and producers.bind(bound, path)["sha256"] == expected,
                "frozen input changed: " + relative)
    manifest = json.loads((SUITE / "cases.json").read_bytes())
    cases = manifest["cases"]
    require(manifest["schema"] == "yavo-driveremit82-cases/1"
            and len(cases) == len({c["id"] for c in cases}) == COUNTS["linux"]
            and sum(not c.get("posix") for c in cases) == COUNTS["win32"], "case inventory")
    old_cases = {c["id"]: c for c in json.loads((OLD / "cases.json").read_bytes())["cases"]}
    spec = importlib.util.spec_from_file_location("driveremit82_frontend_oracle", OLD / "oracle.py")
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    sources = {}
    for key, item in manifest["sources"].items():
        if "legacy" in item:
            source = copy.deepcopy(old_cases[item["legacy"]])
            source["data"] = {part["path"]: oracle.payload(source, part["path"]) for part in source["files"]}
        else:
            source = {"id": key, "input": item["input"], "input_spelling": item.get("spelling", item["input"]),
                      "data": {name: text.encode() for name, text in item["files"].items()}, "loaded": item["loaded"]}
        sources[key] = source
    for case in cases:
        require(case["source"] in sources, "unknown source " + case["id"])
        if case["expect"] in ("text_c", "json_c"):
            require(case["source"] in manifest["products"], "missing independent C identity")
    return manifest, oracle, sources


def document(source, oracle):
    if "files" in source:
        return oracle.evaluate(source)["document"]
    loaded = source["loaded"]
    return producers.driverjson_success([sha_size(source["data"][name]) for name in loaded],
                                        [oracle.display_path(source, name) for name in loaded])


def expected_streams(mode, source, oracle):
    if mode.startswith("json_"):
        status = {"json_c": 0, "json_ok": 0, "json_io": 3, "json_error": 1}[mode]
        return status, document(source, oracle), WRITE_ERROR if mode == "json_io" else b""
    if mode == "text_error":
        return 1, None, oracle.legacy(source)["stderr"].encode()
    return {"text_ok": (0, None, b""), "text_c": (0, None, b""),
            "read": (3, None, b"cannot read input\n"), "text_io": (3, None, WRITE_ERROR),
            "same_early": (2, None, b"refusing to overwrite the source file\n"),
            "usage": (2, None, None)}[mode]


def check_streams(mode, source, oracle, code, out, err):
    status, doc, expected_err = expected_streams(mode, source, oracle)
    failures = []
    if code != status:
        failures.append("exit status")
    if expected_err is None:
        if not err.startswith(b"usage:") or not err.endswith(b"\n"):
            failures.append("missing usage on stderr")
    elif err != expected_err:
        failures.append("stderr bytes")
    if doc is None:
        if out:
            failures.append("unexpected stdout")
    else:
        # The common oracle also checks duplicate keys, JSON types and exactly one LF.
        failures += oracle.check_output({"exit": status, "document": doc}, out, b"", code)
    return failures


def contract_controls(manifest, oracle, sources):
    source = sources["snapshot"]
    doc = document(source, oracle)
    encode = lambda value: json.dumps(value, ensure_ascii=False).encode() + b"\n"
    data = encode(doc)
    altered = copy.deepcopy(doc)
    altered["sources"][1]["sha256"] = "0" * 64
    cases = [("valid_json_io", 3, data, WRITE_ERROR, True),
             ("lost_write_failure", 0, data, WRITE_ERROR, False),
             ("missing_success_document", 3, b"", WRITE_ERROR, False),
             ("missing_write_diagnostic", 3, data, b"", False),
             ("wrong_snapshot", 3, encode(altered), WRITE_ERROR, False),
             ("trailing_json", 3, data + b"{}\n", WRITE_ERROR, False)]
    for name, code, stdout, stderr, accepted in cases:
        require((not check_streams("json_io", source, oracle, code, stdout, stderr)) == accepted, name)
    snapshots = [c for c in manifest["cases"] if "post_mutation_c" in c]
    require(len(snapshots) == 2 and len({c["post_mutation_c"]["sha256"] for c in snapshots}
                | {manifest["products"]["snapshot"]["sha256"]}) == 3, "distinct original and mutated products")
    return [case[0] for case in cases] + ["distinct_snapshot_products"]


class SnapshotData:
    sha = staticmethod(execution.sha)

    @staticmethod
    def payload(source, path):
        return source["data"][path]


def materialize(source, case, cwd, output):
    cwd.mkdir(parents=True)
    for name, data in source["data"].items():
        path = cwd / name
        require(path.resolve().is_relative_to(cwd), "source escaped case directory")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    (cwd / "temporary").mkdir()
    (cwd / "temporary/neighbor").write_bytes(producers.NEIGHBOR)
    (cwd / "program-cache").mkdir()
    setup = case.get("setup")
    if setup == "existing":
        output.write_bytes(producers.OLD_OUTPUT)
    elif setup == "directory":
        output.mkdir()
    elif setup in ("hardlink_root", "hardlink_module", "symlink_root", "symlink_module", "symlink_dangling"):
        target = {"root": source["input"], "module": "shared.yv", "dangling": "missing-target.yv"}[setup.split("_")[1]]
        if setup.startswith("hardlink"):
            os.link(cwd / target, output)
        else:
            output.symlink_to(target)
    if isinstance(setup, dict):
        source["setup"] = setup


def run_case(case, source, oracle, manifest, compiler, suite_work, trap_home, timeout):
    source = copy.copy(source)
    cwd = suite_work / "cases" / case["id"]
    logs = suite_work / "commands" / case["id"]
    logs.mkdir(parents=True)
    spelling = oracle.spelling(source)
    args = [spelling if arg == "@in" else arg for arg in case["argv"]]
    out_name = case.get("output")
    if out_name == "@in":
        out_name = spelling
    output = cwd / out_name if out_name is not None else None
    materialize(source, case, cwd, output)
    poison = case.get("setup") == "poison"
    tmp = str(cwd / ("nonexistent/tmp" if poison else "temporary"))
    env = {"YAVO_HOME": str(cwd / "nonexistent/home" if poison else trap_home),
           "YAVO_CC": "unavailable-backend" if poison else "", "YAVO_DRIVER_PROBE_MODE": "failure",
           "YAVO_NO_CACHE": "1", "YAVO_ALLOC_CHECK": "1", "YAVO_CACHE_DIR": str(cwd / "program-cache"),
           "TMP": tmp, "TEMP": tmp, "TMPDIR": tmp}
    row = {"id": case["id"], "kind": case["kind"], "expect": case["expect"], "commands": {}}
    failures = []

    def command(label, arguments):
        record, stdout, stderr = execution.execute([compiler, *arguments], logs / label,
                                                    cwd, os.environ, env, timeout)
        row["commands"][label] = record
        require(not record["timed_out"] and not record["launch_error"], "compiler timeout or launch failure")
        return record["exit_code"], stdout, stderr

    def standalone(label, wanted):
        dest = logs / (label + ".c")
        code, stdout, stderr = command(label, ["emit-c", spelling, "-o", dest])
        require((code, stdout, stderr) == (0, b"", b"") and dest.is_file(), label + " standalone emit")
        product = dest.read_bytes()
        row[label] = sha_size(product)
        require(row[label] == wanted, label + " C differs from frozen preceding compiler")
        return product

    before = diagnostics.inventory(cwd)
    product = None
    try:
        if case["expect"] in ("json_c", "text_c"):
            product = standalone("original", manifest["products"][case["source"]])
        barrier = diagnostics.SnapshotBarrier(source, cwd, SnapshotData)
        try:
            barrier.start()
            code, out, err = command("test", args)
        finally:
            snapshot = barrier.finish()
            barrier.archive_regular_file()
        row["snapshot"] = snapshot
        failures += snapshot["errors"]
        failures += check_streams(case["expect"], source, oracle, code, out, err)
        expected_after = copy.deepcopy(before)
        for item in snapshot["mutations"]:
            expected_after[item["path"]] = {"kind": "file", "bytes": item["bytes_after"], "sha256": item["sha256_after"]}
        if product is not None:
            if not output.is_file() or output.is_symlink() or output.read_bytes() != product:
                failures.append("exported C differs from original standalone C")
            expected_after[output.relative_to(cwd).as_posix()] = {"kind": "file", **sha_size(product)}
        if "post_mutation_c" in case:
            updated = standalone("mutated", case["post_mutation_c"])
            if updated == product:
                failures.append("source mutation did not change standalone C")
        if case.get("setup") in ("hardlink_root", "hardlink_module"):
            target = source["input"] if case["setup"] == "hardlink_root" else "shared.yv"
            if not os.path.samefile(cwd / target, output):
                failures.append("output hardlink identity changed")
        if case["id"] == "existing_json":
            # stderr writes flush stdout. Merging both descriptors observes the
            # order of the frontend success document and the I/O diagnostic.
            merged = subprocess.run([compiler, *args], cwd=cwd, env={**os.environ, **env},
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=timeout)
            (logs / "combined.bin").write_bytes(merged.stdout)
            row["merged_write_failure"] = {"exit": merged.returncode, **sha_size(merged.stdout)}
            if not merged.stdout.endswith(WRITE_ERROR) or check_streams(
                    "json_io", source, oracle, merged.returncode, merged.stdout[:-len(WRITE_ERROR)], WRITE_ERROR):
                failures.append("frontend success did not precede the write-error diagnostic")
        after = diagnostics.inventory(cwd)
        row["inventory_differences"] = {name: {"expected": expected_after.get(name), "actual": after.get(name)}
                                        for name in sorted(expected_after.keys() | after.keys())
                                        if expected_after.get(name) != after.get(name)}
        if row["inventory_differences"]:
            failures.append("unexpected file effects")
    finally:
        if output is not None and output.is_symlink():
            row["archived_symlink_target"] = os.readlink(output)
            output.unlink()
    row.update(passed=not failures, failures=failures)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check-contract", action="store_true", help="verify independent controls without compilers")
    modes.add_argument("--candidate", type=Path, help="run a preliminary single-compiler check")
    modes.add_argument("--bootstrap-output", type=Path, help="qualify the actual stage1 and stage2")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-driveremit")
    parser.add_argument("--timeout", type=int, default=45)
    args = parser.parse_args()
    bound = {}
    manifest, oracle, sources = load_contract(bound)
    controls = contract_controls(manifest, oracle, sources)
    if args.check_contract:
        print(json.dumps({"status": "passed", "counts": COUNTS, "controls": controls}))
        return 0
    require(sys.platform in COUNTS and args.timeout > 0, "unsupported platform or timeout")
    output = args.output.resolve()
    output.mkdir(exist_ok=True, parents=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    report = {"schema": "yavo-selfhost-driveremit-acceptance/1", "status": "running",
              "formal": args.candidate is None, "platform": sys.platform, "work": str(work),
              "contract_controls": controls, "cases": [], "excluded": []}

    def save():
        for directory in [work, output]:
            producers.save(directory / "receipt.json", report)

    try:
        for name in [Path(__file__), Path(diagnostics.__file__), Path(execution.__file__), Path(producers.__file__)]:
            producers.bind(bound, name)
        if args.candidate:
            drivers = [("candidate", args.candidate.resolve())]
            zig = producers.installed_zig(producers.lock_version())
        else:
            drivers, bootstrap = producers.bootstrap_drivers(args.bootstrap_output or ROOT / "compiler/target/ci/selfhost", bound)
            report["bootstrap"] = bootstrap
            zig = Path(bootstrap["zig"]["path"])
        producers.bind(bound, zig)
        trap_home = work / "trap"
        probe = trap_home / "toolchains" / ("zig-" + producers.host_key() + "-" + producers.lock_version()) / ("zig" + producers.EXE)
        probe.parent.mkdir(parents=True)
        probe_source = ROOT / "selfhost/tests/driver49/native_probe.c"
        flags = ["-municode"] if os.name == "nt" else []
        with tempfile.TemporaryDirectory(prefix="yavo-driveremit-cache-") as cache:
            cache_env = {"ZIG_GLOBAL_CACHE_DIR": str(Path(cache) / "global"), "ZIG_LOCAL_CACHE_DIR": str(Path(cache) / "local")}
            result, _, _ = execution.execute([zig, "cc", "-std=c17", "-O0", *flags, probe_source, "-o", probe],
                                               work / "probe-build", work, os.environ, cache_env, 240)
        report["trap_build"] = result
        require(producers.completed(result) and probe.is_file(), "build backend invocation marker")
        producers.bind(bound, probe)
        result, _, _ = execution.execute([probe, "cc"], work / "trap-control", work, os.environ,
                                         {"YAVO_DRIVER_PROBE_MODE": "failure"}, args.timeout)
        report["trap_control"] = result
        require(producers.completed(result, 23) and (work / "backend-argv.bin").is_file(), "failed backend marker control")
        selected = [c for c in manifest["cases"] if os.name != "nt" or not c.get("posix")]
        report["excluded"] = [c["id"] for c in manifest["cases"] if c not in selected]
        report["applicable_cases_per_driver"] = len(selected)
        require(len(selected) == COUNTS[sys.platform], "applicable inventory differs")
        report["drivers"] = [{"id": label, **producers.bind(bound, path)} for label, path in drivers]
        for label, compiler in drivers:
            for case in selected:
                row = run_case(case, sources[case["source"]], oracle, manifest, compiler,
                               work / label, trap_home, args.timeout)
                row["driver"] = label
                report["cases"].append(row)
                print(label + "/" + case["id"] + ": " + ("PASS" if row["passed"] else repr(row["failures"])), flush=True)
            save()
        require(all(execution.digest(path) == expected for path, expected in bound.items()), "bound input changed")
        report["passed"] = sum(c["passed"] for c in report["cases"])
        report["failed"] = len(report["cases"]) - report["passed"]
        report["kind_counts"] = dict(Counter(c["kind"] for c in report["cases"]))
        report["case_count"] = len(report["cases"])
        require(report["case_count"] == len(drivers) * len(selected) and report["failed"] == 0, "incomplete or failed inventory")
        report["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as exc:
        report.update(status="failed", error=repr(exc))
        print("FAIL:", repr(exc), flush=True)
    finally:
        report["input_identities"] = bound
        save()
    return 0 if report["status"] in ("passed", "preliminary_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

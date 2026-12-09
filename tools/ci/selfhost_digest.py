#!/usr/bin/env python3
"""Require frozen SHA-256 vectors from qualified bootstrap stage1/stage2."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as execution
import selfhost_driver as producer

ROOT = Path(__file__).resolve().parents[2]
VECTORS = ROOT / "selfhost/tests/digest50"
# The seed and bootstrap use this same checked-in inventory.
sys.path.insert(0, str(ROOT / "selfhost"))
from bootstrap import COMPILER_PARTS as BOOTSTRAP_PARTS

COMPILER_PARTS = set(BOOTSTRAP_PARTS)
VECTOR_CASES = 46
VECTOR_EXECUTIONS = 184
LIVE_VECTOR_EXECUTIONS = 276
EXE = ".exe" if os.name == "nt" else ""


def vector_oracle():
    spec = importlib.util.spec_from_file_location("digest50_vector_oracle", VECTORS / "verify.py")
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    return oracle


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_identity(record, bound):
    current = producer.bind(bound, Path(record["path"]))
    require(current == record, "recorded file identity changed: " + record["path"])
    return current


def complete_producer(path, bound, *, frozen=False):
    # The standard-error gate still uses the explicit historical live contract.
    # Keep that shared entry point intact until that gate is migrated.
    path = path.resolve()
    if path.is_dir():
        path /= "receipt.json"
    receipt = json.loads(path.read_bytes())
    if frozen:
        import core_environment
        core_environment.inspect(ROOT, os.environ, require_source_free=True)
        require(receipt.get("validation_tier") == "full-fixtures"
                and receipt.get("reference_mode") == "frozen-fixtures"
                and "stage0" not in receipt.get("inputs", {}),
                "digest acceptance requires complete source-free frozen bootstrap")
        reference = None
    else:
        reference = producer.live_reference(receipt, "SHA-256 reference vectors")
    parts = receipt.get("inputs", {}).get("compiler_bundle", {}).get("parts", [])
    require(len(parts) == len(COMPILER_PARTS) and {part["file"] for part in parts} == COMPILER_PARTS,
            "digest acceptance requires the complete compiler bundle")
    drivers, source = producer.bootstrap_drivers(path, bound)
    if frozen:
        require("full_fixtures" in source, "complete frozen semantic replay required")
    manifest_path = ROOT / "selfhost/tests/cases.json"
    manifest = json.loads(manifest_path.read_bytes())
    require(producer.digest(manifest_path) == receipt["inputs"]["manifest_sha256"],
            "bootstrap no longer binds the current fixture manifest")
    require(producer.digest(ROOT / "selfhost/bootstrap.py") == receipt["inputs"]["harness_sha256"],
            "bootstrap was produced by a different harness")
    expected_ids = [case["id"] for case in manifest["cases"]]
    actual_ids = [case["id"] for case in receipt["cases"]]
    require(len(expected_ids) == len(set(expected_ids)), "duplicate current bootstrap case IDs")
    require(len(actual_ids) == len(set(actual_ids)) and set(actual_ids) == set(expected_ids),
            "bootstrap does not contain the complete current case inventory")
    require(receipt["passed"] == receipt["total"] == len(expected_ids),
            "bootstrap did not pass the complete current case inventory")
    producer.bind(bound, manifest_path)
    producer.bind(bound, ROOT / "selfhost/bootstrap.py")
    zig = Path(receipt["inputs"]["zig"]["path"]).resolve()
    compilers = ([("stage0", Path(reference["path"]).resolve())] if reference else []) + [
        (name, binary.resolve()) for name, binary in drivers]
    roles = (["stage1", "stage2"] if frozen else ["stage0", "stage1", "stage2"])
    require([name for name, _ in compilers] == roles, "unexpected bootstrap compiler roles")
    require(len({str(binary) for _, binary in compilers}) == len(roles), "bootstrap compiler paths overlap")
    source.update(receipt_identity=producer.bind(bound, path), cases=receipt["total"],
                  checks_passed=receipt["checks_passed"], checks_skipped=receipt["checks_skipped"],
                  source_modules=len(parts), manifest=producer.bind(bound, manifest_path),
                  harness=producer.bind(bound, ROOT / "selfhost/bootstrap.py"))
    return compilers, zig, source


def frozen_vectors(bound):
    freeze_path = VECTORS / "freeze.json"
    manifest_path = VECTORS / "vectors.json"
    oracle = vector_oracle()
    cases, expected_output = oracle.frozen_expected()
    require(len(cases) == VECTOR_CASES, "frozen digest case count differs")
    for relative in json.loads(freeze_path.read_bytes())["inputs"]:
        producer.bind(bound, ROOT / relative)
    return expected_output, {
        "cases": VECTOR_CASES, "freeze": producer.bind(bound, freeze_path),
        "vectors": producer.bind(bound, manifest_path),
        "fixture": producer.bind(bound, ROOT / "selfhost/tests/digest50_test.yv"),
        "expected_stdout_sha256": hashlib.sha256(expected_output).hexdigest(),
    }


def verify_result(path, compilers, zig, expected_output, bound):
    path = path.resolve()
    result = json.loads(path.read_bytes())
    roles = [role for role, _ in compilers]
    live = roles == ["stage0", "stage1", "stage2"]
    require(live or roles == ["stage1", "stage2"], "unexpected digest producer roles")
    executions = LIVE_VECTOR_EXECUTIONS if live else VECTOR_EXECUTIONS
    require(result.get("schema") == "yavo-digest50-validation/1" and result.get("status") == "passed"
            and result.get("reference_mode") == ("live-stage0" if live else "frozen-fixtures"),
            "underlying digest validation did not pass in the requested mode")
    require(result.get("cases") == VECTOR_CASES and result.get("executions") == executions,
            "underlying digest execution inventory differs")
    work = Path(result["work"])
    require(work == work.resolve() and work.parent == path.parent and work.name.startswith("run-"),
            "underlying digest working directory")
    require(result.get("inputs_unchanged") is True and result.get("isolated_zig_caches_removed") is True
            and all(not (work / name).exists() for name in ("zig-global-cache", "zig-local-cache")),
            "underlying digest inputs or cache cleanup did not pass")
    input_rows = result["inputs"]
    recorded = {str(Path(row["path"]).resolve()): row for row in input_rows}
    require(len(recorded) == len(input_rows), "duplicate underlying input identities")
    for row in input_rows:
        checked_identity(row, bound)
    required_inputs = [binary for _, binary in compilers] + [zig, VECTORS / "verify.py",
                       VECTORS / "vectors.json", VECTORS / "freeze.json",
                       ROOT / "selfhost/digest.yv", ROOT / "selfhost/tests/digest50_test.yv",
                       ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock"]
    require(set(recorded) == {str(p.resolve()) for p in required_inputs},
            "underlying digest compiler/source inventory differs")
    for name, wanted in (("main.yv", (ROOT / "selfhost/tests/digest50_test.yv").read_bytes()),
                         ("digest.yv", (ROOT / "selfhost/digest.yv").read_bytes()),
                         ("expected.stdout", expected_output)):
        require((work / name).read_bytes() == wanted, "underlying digest copied input changed: " + name)
        producer.bind(bound, work / name)
    role_names = {"selfhost-1": "stage1", "selfhost-2": "stage2"}
    if live:
        role_names = {"stage0": "stage0", **role_names}
    binaries = dict(compilers)
    expected_runs = [(name, mode) for name in role_names for mode in ("debug", "release")]
    actual_runs = [(row["frontend"], row["mode"]) for row in result["runs"]]
    require(actual_runs == expected_runs, "underlying digest product inventory differs")
    labels = {"zig-version": [zig, "version"]}
    for frontend, role in role_names.items():
        c = work / (frontend + ".c")
        labels[frontend + "-emit"] = ([binaries[role], "check", work / "main.yv", "--emit-c", c]
                                      if role == "stage0" else
                                      [binaries[role], "emit-c", work / "main.yv", "-o", c])
        for mode in ("debug", "release"):
            binary = work / (frontend + "-" + mode + EXE)
            flags = ["-O0", "-g"] if mode == "debug" else ["-O2", "-s"]
            labels[frontend + "-" + mode + "-build"] = [
                zig, "cc", "-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", *flags,
                "-I", ROOT / "compiler/runtime", c, "-o", binary]
            labels[frontend + "-" + mode + "-run"] = [binary]
    rows = result["commands"]
    require([row["label"] for row in rows] == list(labels), "underlying digest command inventory differs")
    overrides = {"ZIG_GLOBAL_CACHE_DIR": str(work / "zig-global-cache"),
                 "ZIG_LOCAL_CACHE_DIR": str(work / "zig-local-cache"),
                 "YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"}
    commands = {}
    for row in rows:
        label = row["label"]
        require(row["argv"] == list(map(str, labels[label])) and row["cwd"] == str(work)
                and row["environment_overrides"] == overrides, label + " invocation")
        require(type(row.get("exit_code")) is int and row["exit_code"] == 0
                and row.get("timed_out") is False and not row.get("launch_error"), label + " completion")
        for stream in ("stdout", "stderr"):
            require(Path(row[stream]["path"]) == work / (label + "." + stream), label + " stream path")
            checked_identity(row[stream], bound)
        if label == "zig-version":
            require(Path(row["stdout"]["path"]).read_bytes().decode().strip() == producer.lock_version(),
                    "digest locked Zig version")
        elif label.endswith("-emit"):
            require(Path(row["stdout"]["path"]).read_bytes() == Path(row["stderr"]["path"]).read_bytes() == b"",
                    label + " frontend wrote output")
        elif label.endswith("-run"):
            require(Path(row["stdout"]["path"]).read_bytes() == expected_output
                    and Path(row["stderr"]["path"]).read_bytes() == b"", label + " vector output")
        commands[label] = row
    runs = []
    for row in result["runs"]:
        frontend, mode = row["frontend"], row["mode"]
        label = frontend + "-" + mode
        require(row["cases"] == row["passed"] == VECTOR_CASES and row["alloc_check"] is True,
                "digest vector or allocation check failed")
        require(Path(row["generated_c"]["path"]) == work / (frontend + ".c")
                and Path(row["binary"]["path"]) == work / (label + EXE)
                and row["output"] == commands[label + "-run"]["stdout"], label + " product identity")
        for name in ("generated_c", "binary", "output"):
            require(row[name]["bytes"] > 0, label + " empty product")
            checked_identity(row[name], bound)
        runs.append({**row, "frontend": role_names[frontend], "underlying_frontend": frontend})
    return {"receipt": producer.bind(bound, path), "status": result["status"],
            "cases": result["cases"], "executions": result["executions"],
            "inputs_unchanged": True, "isolated_zig_caches_removed": True,
            "command_count": len(rows)}, runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, default=ROOT / "compiler/target/ci/selfhost")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-digest")
    parser.add_argument("--live-reference", action="store_true", help="explicit historical three-frontend comparison")
    args = parser.parse_args()
    frozen = not args.live_reference
    output = args.output.resolve()
    upstream_path = args.bootstrap_output.resolve()
    if upstream_path == output or upstream_path == output / "receipt.json":
        parser.error("bootstrap and digest receipts need distinct output paths")
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    bound = {}
    report = {"schema": "yavo-selfhost-digest/1", "status": "running", "formal": True,
              "required": True, "work": str(work), "checks": [], "runs": [],
              "reference_mode": "frozen-fixtures" if frozen else "live-stage0",
              "scope": "Frozen SHA-256 vectors through qualified stage1/stage2"
                       + (" and explicit live Rust stage0" if not frozen else "")
                       + "; Debug/Release with YV_ALLOC_CHECK",
              "host": {"platform": sys.platform, "machine": platform.machine()},
              "started_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    producer.save(output / "receipt.json", report)
    try:
        for path in (Path(__file__), Path(producer.__file__), Path(execution.__file__),
                     VECTORS / "verify.py", Path(sys.executable)):
            producer.bind(bound, path)
        if frozen:
            import core_environment
            producer.bind(bound, Path(core_environment.__file__))
            report["source_free_before"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
        compilers, zig, report["bootstrap"] = complete_producer(args.bootstrap_output, bound, frozen=frozen)
        report["compilers"] = [{"role": role, **producer.bind(bound, binary)} for role, binary in compilers]
        report["zig"] = producer.bind(bound, zig)
        report["checks"].append({"id": "complete_bootstrap_producer", "passed": True})
        expected_output, report["frozen_vectors"] = frozen_vectors(bound)
        report["checks"].append({"id": "frozen_vector_inventory", "passed": True})
        underlying = work / "vectors"
        argv = [sys.executable, str(VECTORS / "verify.py")]
        for role, compiler in compilers:
            argv.extend(["--stage0" if role == "stage0" else "--selfhost", str(compiler)])
        argv.extend(["--zig", str(zig), "--output", str(underlying)])
        record, stdout, stderr = execution.execute(argv, work / "commands/vectors", ROOT,
                                                   dict(os.environ), {}, 2400)
        report["command"] = record
        require(producer.completed(record), "digest vector runner failed: " +
                (stderr + stdout).decode("utf-8", "replace")[-4000:])
        report["underlying"], report["runs"] = verify_result(
            underlying / "receipt.json", compilers, zig, expected_output, bound)
        report["checks"].append({"id": ("two_frontend_four_product_vectors" if frozen else
                                         "three_frontend_six_product_vectors"), "passed": True})
        count = VECTOR_EXECUTIONS if frozen else LIVE_VECTOR_EXECUTIONS
        if frozen:
            report["source_free_after"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
        report.update(cases=VECTOR_CASES, executions=count, passed=count, failed=0)
    except Exception as error:
        report.update(status="failed", error=str(error))
    finally:
        changed = [path for path, expected in bound.items()
                   if not Path(path).is_file() or producer.digest(Path(path)) != expected]
        report["bound_inputs"] = bound
        report["changed_inputs"] = changed
        report["checks"].append({"id": "inputs_unchanged_during_run", "passed": not changed})
        if changed:
            report.update(status="failed", error="bound inputs changed during digest acceptance")
        if report["status"] == "running":
            report["status"] = "passed"
        report["checks_passed"] = sum(row["passed"] for row in report["checks"])
        report["completed_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        producer.save(output / "receipt.json", report)
    print(json.dumps({"status": report["status"], "receipt": str(output / "receipt.json"),
                      "executions": report.get("executions", 0), "error": report.get("error")}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

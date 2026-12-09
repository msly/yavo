#!/usr/bin/env python3
"""Independent native acceptance of ordinary Yavo-written build/run."""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as execution

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "selfhost/tests/driver49"
EXE = ".exe" if os.name == "nt" else ""
EXPECTED_PLATFORM_COUNTS = {"linux": 55, "darwin": 55, "win32": 52}
NEIGHBOR = b"pre-existing temporary-root neighbor\n"
OLD_OUTPUT = b"pre-existing output, must survive a frontend failure\n"
DRIVERJSON_PROMOTIONS = ROOT / "selfhost/tests/driverjson81/promotions.json"
DRIVERJSON_REPLACEMENTS = {
    ("driver49", "usage_json_boundary"): "promoted_driver49_build_json",
    ("diagnostics50", "usage_build_json"): "promoted_diagnostics50_build_json",
    ("diagnostics50", "usage_run_json"): "promoted_diagnostics50_run_json",
}
DRIVERJSON_BACKEND_ERROR = "YAVO_CC overrides are not supported by the locked selfhost driver\n"
HISTORICAL_DRIVER_PROMOTIONS = ROOT / "selfhost/tests/driverjson81/historical-driver49-promotions.json"
BUILDEMIT_PROMOTION = ROOT / "selfhost/tests/buildemit83/legacy-promotions.json"
BUILDEMIT_PROMOTION_SHA = "9b09152d8f425239907fb2d923c6ff490b3f40d0be88346978e4fdc07528133b"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bind(bound, path):
    path = Path(path).resolve()
    value = digest(path)
    if str(path) in bound and bound[str(path)] != value:
        raise ValueError("bound file changed: " + str(path))
    bound[str(path)] = value
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": value}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def completed(record, code=0):
    return record["exit_code"] == code and not record["timed_out"] and not record["launch_error"]


def host_key():
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}[machine]
    host = {"linux": "linux", "darwin": "macos", "win32": "windows"}[sys.platform]
    return arch + "-" + host


def lock_version():
    for line in (ROOT / "compiler/toolchain.lock").read_text().splitlines():
        if line.strip().startswith("zig_version"):
            return line.split("=", 1)[1].strip()
    raise ValueError("toolchain lock has no version")


def installed_zig(version):
    if "YAVO_HOME" in os.environ:
        home = Path(os.environ["YAVO_HOME"])
    else:
        home = Path.home() / ".yavo"
    return (home / "toolchains" / ("zig-" + host_key() + "-" + version) / ("zig" + EXE)).resolve()


def reference_mode(receipt):
    # Earlier receipts always bound a live reference executable.
    mode = receipt.get("reference_mode", "live-stage0")
    has_stage0 = "stage0" in receipt["inputs"]
    tier = receipt.get("validation_tier")
    if mode == "live-stage0" and has_stage0 and tier in (None, "core", "full"):
        return mode
    if mode == "frozen-fixtures" and not has_stage0 and tier in ("core", "full-fixtures"):
        return mode
    raise ValueError("inconsistent bootstrap reference mode and inputs")


def live_reference(receipt, purpose):
    if reference_mode(receipt) != "live-stage0":
        raise ValueError(purpose + " requires a live Rust stage0")
    return receipt["inputs"]["stage0"]


def bootstrap_drivers(path, bound):
    receipt_path = path.resolve()
    if receipt_path.is_dir():
        receipt_path /= "receipt.json"
    receipt_bytes = receipt_path.read_bytes()
    receipt_sha256 = hashlib.sha256(receipt_bytes).hexdigest()
    receipt = json.loads(receipt_bytes)
    del receipt_bytes
    if (receipt.get("schema") != "yavo-selfhost-bootstrap/1" or receipt.get("status") != "passed"
            or receipt.get("failed") != 0 or receipt.get("checks_failed") != 0
            or receipt.get("self_hosted") is not True
            or receipt.get("achieved") != "self-hosted-fixed-point"):
        raise ValueError("formal driver acceptance requires a successful complete bootstrap")
    checks = {row["id"]: row for row in receipt["checks"]}
    for name in ("inputs_unchanged_during_run", "self_compilation_fixed_point",
                 "stage3_binary_reproduces_stage2"):
        if checks.get(name, {}).get("passed") is not True:
            raise ValueError("bootstrap lacks required check: " + name)
    inputs = receipt["inputs"]
    for name, source in (("runtime_sha256", ROOT / "compiler/runtime/yavo_rt.h"),
                         ("toolchain_lock_sha256", ROOT / "compiler/toolchain.lock")):
        if digest(source) != inputs[name]:
            raise ValueError("bootstrap no longer binds current " + str(source))
        bind(bound, source)
    bundle = inputs["compiler_bundle"]
    names = {part["file"] for part in bundle["parts"]}
    if not {"driver.yv", "runtime_source.yv"}.issubset(names):
        raise ValueError("bootstrap source bundle predates the ordinary driver")
    for part in bundle["parts"]:
        for source in (ROOT / "selfhost" / part["file"], Path(bundle["directory"]) / part["file"]):
            if digest(source) != part["sha256"]:
                raise ValueError("bootstrap compiler source changed: " + str(source))
            bind(bound, source)
    mode = reference_mode(receipt)
    executables = ["zig", "subset_compiler"]
    if mode == "live-stage0":
        executables.append("stage0")
    for name in executables:
        source = Path(inputs[name]["path"])
        if digest(source) != inputs[name]["sha256"]:
            raise ValueError("bootstrap executable identity changed: " + name)
        bind(bound, source)
    work = Path(receipt["work"]).resolve()
    if not work.is_relative_to(receipt_path.parent):
        raise ValueError("bootstrap work directory escapes receipt directory")
    stage2 = work / "stages/stage2" / ("yavo-selfhost" + EXE)
    fixed_c = work / "stages/stage2/yavo-selfhost.c"
    if digest(stage2) != receipt["stages"]["stage2_sha256"]:
        raise ValueError("actual final stage2 differs from bootstrap")
    if digest(fixed_c) != receipt["stages"]["stage2_c"]["sha256"]:
        raise ValueError("fixed-point C differs from bootstrap")
    if bind(bound, receipt_path)["sha256"] != receipt_sha256:
        raise ValueError("bootstrap receipt changed while reading its producers")
    bind(bound, stage2)
    bind(bound, fixed_c)
    drivers = [("stage1", Path(inputs["subset_compiler"]["path"])), ("stage2", stage2)]
    qualification = {
        "receipt": str(receipt_path), "receipt_sha256": receipt_sha256,
        "bundle": bundle, "fixed_c": str(fixed_c), "zig": inputs["zig"], "reference_mode": mode,
    }
    if receipt.get("validation_tier") == "full-fixtures":
        import full_fixture_receipt
        qualification["full_fixtures"] = full_fixture_receipt.verify(receipt, work, [p for _, p in drivers])
    return drivers, qualification


def frozen_inputs(bound):
    freeze_path = FIXTURES / "freeze.json"
    freeze = json.loads(freeze_path.read_bytes())
    if freeze["schema"] != "yavo-driver49-frozen-oracle/1":
        raise ValueError("unknown frozen driver oracle")
    for name, value in freeze["sha256"].items():
        source = FIXTURES / name
        if digest(source) != value:
            raise ValueError("frozen driver input changed: " + name)
        bind(bound, source)
    bind(bound, freeze_path)
    manifest = json.loads((FIXTURES / "cases.json").read_bytes())
    cases = manifest["cases"]
    if manifest["schema"] != "yavo-selfhost-driver-cases/1" or len(cases) != 55:
        raise ValueError("frozen driver case inventory changed")
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("duplicate driver case ID")
    for host, count in EXPECTED_PLATFORM_COUNTS.items():
        if sum(host in case["platforms"] for case in cases) != count:
            raise ValueError("frozen platform inventory changed")
    return manifest


def supplemental_inputs(bound):
    freeze_path = FIXTURES / "supplemental-freeze.json"
    freeze = json.loads(freeze_path.read_bytes())
    source = FIXTURES / "supplemental-cases.json"
    if (freeze["schema"] != "yavo-driver49-supplemental-freeze/1"
            or freeze["sha256"] != digest(source)
            or freeze["primary_freeze_unchanged"] != digest(FIXTURES / "freeze.json")):
        raise ValueError("supplemental frozen regression identity changed")
    result = json.loads(source.read_bytes())
    cases = result["cases"]
    if (result["schema"] != "yavo-driver49-supplemental-cases/1" or len(cases) != 2
            or {case["id"] for case in cases} !=
            {"relative_temporary_dash", "relative_temporary_responsefile"}):
        raise ValueError("supplemental regression inventory changed")
    bind(bound, source)
    bind(bound, freeze_path)
    return cases


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def driverjson_success(files, paths):
    """An authored empty diagnostic document, derived only from frozen inputs."""
    return {"schema": "yavo-diagnostics/p0", "frontend": "selfhost",
            "diagnostic_mode": "first-error", "file": paths[0],
            "source_sha256": files[0]["sha256"],
            "sources": [{"path": path, "bytes": item["bytes"], "sha256": item["sha256"]}
                        for item, path in zip(files, paths)],
            "error_count": 0, "warning_count": 0, "diagnostics": []}


def promote_historical_driver(manifest, bound):
    """Repair one frozen float62 boundary without changing any other rejection."""
    record = json.loads(HISTORICAL_DRIVER_PROMOTIONS.read_bytes())
    rows = record.get("promotions", [])
    if (record.get("schema") != "yavo-driver49-historical-promotions/1"
            or record.get("applied_in") != 81 or record.get("capability_batch") != 62
            or record.get("source_bytes_unchanged") is not True
            or record.get("base_manifest_sha256") != digest(FIXTURES / "cases.json")
            or record.get("base_freeze_sha256") != digest(FIXTURES / "freeze.json")
            or len(rows) != 1 or rows[0]["id"] != "unsupported_language_boundary"):
        raise ValueError("historical driver promotion inventory or baseline differs")
    effective = copy.deepcopy(manifest)
    case = next(case for case in effective["cases"] if case["id"] == rows[0]["id"])
    row = rows[0]
    source = FIXTURES / "unsupported.yv"
    identity = {"fixture": "selfhost/tests/driver49/unsupported.yv", "bytes": 45,
                "sha256": "49d5e31404ad978e95d6597150427d775bd30947f613238f0822ce59fd042bd9"}
    # This exact frozen program prints a single float literal. The authored
    # runtime bytes were calibrated with frozen Rust stage0, not this batch's
    # implementation. No other U0001 case is selected or relaxed.
    expected = {"exit": 0, "stdout": "", "stderr": "empty", "temp": "clean",
                "source_bytes": "unchanged", "temporary_neighbor": "unchanged", "program_cache": "empty",
                "program": {"exit": 0, "stdout": "1.5\n", "stderr": "empty"}}
    if (hashlib.sha256(canonical_json(case)).hexdigest() != row["before_case_sha256"]
            or canonical_json(case["expected"]) != canonical_json(row["before_expected"])
            or case.get("stderr_contains") != row["before_stderr_contains"]
            or case.get("kind") != "frontend_only" or case.get("stderr_contains") != ["U0001"]
            or canonical_json(row["source"]) != canonical_json(identity)
            or source.stat().st_size != identity["bytes"] or digest(source) != identity["sha256"]
            or canonical_json(row["after_expected"]) != canonical_json(expected)):
        raise ValueError("historical float62 driver identity or authored expectation differs")
    bind(bound, source)
    case.pop("stderr_contains")
    case["kind"], case["expected"] = "real_build", expected
    case["historical_promotion"] = "float62"
    return effective, {"record": bind(bound, HISTORICAL_DRIVER_PROMOTIONS),
                       "applied_in": 81, "capability_batch": 62, "ids": [case["id"]],
                       "source_bytes_unchanged": True, "live_replay": True}


def promote_driverjson(manifest, suite, bound):
    """Replay three exact former CLI rejections under the explicit batch81 contract."""
    record = json.loads(DRIVERJSON_PROMOTIONS.read_bytes())
    rows = record.get("promotions", [])
    if (record.get("schema") != "yavo-driverjson81-promotions/1"
            or record.get("batch") != 81 or record.get("source_bytes_unchanged") is not True
            or len(rows) != len(DRIVERJSON_REPLACEMENTS)
            or {(row["suite"], row["id"]) for row in rows} != set(DRIVERJSON_REPLACEMENTS)
            or set(record.get("baselines", {})) != {"driver49", "diagnostics50"}
            or suite not in record["baselines"]):
        raise ValueError("driver JSON promotion inventory changed")
    originals = {}
    for name, identity in record["baselines"].items():
        directory = ROOT / "selfhost/tests" / name
        source = directory / "cases.json"
        freeze = directory / "freeze.json"
        if (identity != {"manifest": str(source.relative_to(ROOT)).replace("\\", "/"),
                         "manifest_sha256": digest(source), "freeze_sha256": digest(freeze)}):
            raise ValueError("driver JSON frozen baseline identity changed: " + name)
        bind(bound, source)
        bind(bound, freeze)
        originals[name] = json.loads(source.read_bytes())
    replacement_path = ROOT / "selfhost/tests/driverjson81/cases.json"
    replacements = json.loads(replacement_path.read_bytes())
    replacement_cases = {case["id"]: case for case in replacements["cases"]}
    if (replacements.get("schema") != "yavo-driverjson81-cases/1"
            or len(replacement_cases) != len(replacements["cases"])):
        raise ValueError("driver JSON replacement inventory changed")
    bind(bound, replacement_path)
    effective = copy.deepcopy(manifest)
    by_id = {case["id"]: case for case in effective["cases"]}
    promoted = []
    for row in rows:
        name, case_id = row["suite"], row["id"]
        original_manifest = originals[name]
        original = next(case for case in original_manifest["cases"] if case["id"] == case_id)
        directory = ROOT / "selfhost/tests" / name
        if name == "driver49":
            files = [{"path": filename, "fixture": "selfhost/tests/driver49/" + filename,
                      "bytes": (directory / filename).stat().st_size,
                      "sha256": digest(directory / filename)} for filename in ("main.yv", "utility.yv")]
            paths = [original_manifest["source_directory"] + "/" + item["path"] for item in files]
            expected = copy.deepcopy(next(case for case in original_manifest["cases"]
                                          if case["id"] == "build_default_name")["expected"])
        else:
            files = [{**item, "fixture": "selfhost/tests/diagnostics50/" + item["fixture"]}
                     for item in original["files"]]
            paths = [original["input"]]
            expected = {"exit": 3, "stderr": DRIVERJSON_BACKEND_ERROR}
        expected["document"] = driverjson_success(files, paths)
        replacement_id = DRIVERJSON_REPLACEMENTS[(name, case_id)]
        if (hashlib.sha256(canonical_json(original)).hexdigest() != row["before_case_sha256"]
                or canonical_json(original["expected"]) != canonical_json(row["before_expected"])
                or canonical_json(files) != canonical_json(row["files"])
                or canonical_json(expected) != canonical_json(row["after_expected"])
                or row["replacement_case"] != replacement_id
                or replacement_id not in replacement_cases):
            raise ValueError("driver JSON promotion precondition or expectation differs: " + case_id)
        replacement = replacement_cases[replacement_id]
        replacement_source = replacements["sources"][replacement["source"]]
        frozen_sources = {(ROOT / item["fixture"]).resolve(): (item["bytes"], item["sha256"])
                          for item in files}
        replacement_sources = {(ROOT / "selfhost/tests/diagnostics50" / item["fixture"]).resolve():
                               (item["bytes"], item["sha256"]) for item in replacement_source["files"]}
        if (len(replacement_source["files"]) != len(files) or replacement_sources != frozen_sources):
            raise ValueError("driver JSON replacement source identity differs: " + replacement_id)
        for source, (size, sha256) in frozen_sources.items():
            if source.stat().st_size != size or digest(source) != sha256:
                raise ValueError("driver JSON source bytes changed: " + str(source))
            bind(bound, source)
        if name != suite:
            continue
        case = by_id[case_id]
        if canonical_json(case) != canonical_json(original):
            raise ValueError("driver JSON promotion overlaps another change: " + case_id)
        case["expected"] = copy.deepcopy(expected)
        case["promotion"] = replacement_id
        if name == "driver49":
            case["kind"], case["default_output"] = "real_build", True
            # The frozen manifest uses portable '/' spelling; the old runner's
            # original @source argument uses the host's Path spelling.
            native_paths = [str(Path(original_manifest["source_directory"]) / item["path"])
                            for item in files]
            case["expected"]["document"] = driverjson_success(files, native_paths)
        else:
            case["kind"], case["loaded"] = "driver_json", [case["input"]]
        promoted.append(case_id)
    oracle_path = ROOT / "selfhost/tests/diagnostics50/oracle.py"
    freeze = json.loads((oracle_path.parent / "freeze.json").read_bytes())
    if digest(oracle_path) != freeze["sha256"]["oracle.py"]:
        raise ValueError("frozen diagnostic JSON comparator changed")
    bind(bound, oracle_path)
    spec = importlib.util.spec_from_file_location("driverjson81_frozen_comparator", oracle_path)
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    return effective, oracle, {"batch": 81, "record": bind(bound, DRIVERJSON_PROMOTIONS),
                               "ids": sorted(promoted), "source_bytes_unchanged": True,
                               "live_replay": True,
                               "replacement_cases": sorted(DRIVERJSON_REPLACEMENTS[(suite, name)]
                                                           for name in promoted)}


def reviewed_buildemit_location(record, bound):
    """Derive the amended golden from historical C and original source columns."""
    directory = ROOT / "selfhost/tests/p0sanitize99"
    path = directory / "driver49-location.json"
    amendment = json.loads(path.read_bytes())
    identity = bind(bound, path)
    if (amendment.get("schema") != "yavo-driver49-panic-location-amendment/1"
            or amendment.get("base_promotion_sha256") != BUILDEMIT_PROMOTION_SHA
            or amendment.get("source_sha256") != record["fixtures"]["main.yv"]
            or amendment.get("source_bytes_unchanged") is not True
            or set(amendment["products"]) != {"posix", "windows"}):
        raise ValueError("panic-location amendment identity")
    source = (FIXTURES / "main.yv").read_text(encoding="utf-8").splitlines()
    expected = []
    for line, text in enumerate(source, 1):
        import re
        for match in re.finditer(r"arguments\[", text):
            expected.append({"line": line, "old_column": match.end(), "new_column": match.start()+1})
    if amendment["changes"] != expected or len(expected) != 3:
        raise ValueError("panic-location amendment differs from source spans")
    for platform, row in amendment["products"].items():
        old = directory / (platform + "-before.c")
        bound_old = bind(bound, old)
        historical = record["prior_standalone_c"][platform]
        if row["before"] != historical or any(bound_old[k] != v for k,v in historical.items()):
            raise ValueError("panic-location historical C identity")
        data = old.read_bytes()
        for change in expected:
            before = f", {change['line']}, {change['old_column']});".encode()
            after = f", {change['line']}, {change['new_column']});".encode()
            lines = [x for x in data.splitlines(keepends=True) if b"yv_vec_at(" in x and before in x]
            if len(lines) != 1:
                raise ValueError("panic-location historical call identity")
            data = data.replace(lines[0], lines[0].replace(before, after), 1)
        if row["after"] != {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}:
            raise ValueError("panic-location amended C identity")
    return amendment, identity


def promote_buildemit(manifest, bound):
    """Keep the exact driver49 operands and run the default executable plus C export."""
    identity = bind(bound, BUILDEMIT_PROMOTION)
    if identity["sha256"] != BUILDEMIT_PROMOTION_SHA:
        raise ValueError("build C export promotion record differs")
    record = json.loads(BUILDEMIT_PROMOTION.read_bytes())
    if (digest(FIXTURES / "cases.json") != record["base_manifest_sha256"]
            or digest(FIXTURES / "freeze.json") != record["base_freeze_sha256"]):
        raise ValueError("build C export promotion baseline differs")
    for name, wanted in record["fixtures"].items():
        if bind(bound, FIXTURES / name)["sha256"] != wanted:
            raise ValueError("build C export promotion fixture differs: " + name)
    effective = copy.deepcopy(manifest)
    case = next(c for c in effective["cases"] if c["id"] == record["id"])
    if hashlib.sha256(canonical_json(case)).hexdigest() != record["before_case_sha256"]:
        raise ValueError("build C export promotion overlaps a changed case")
    original = json.loads((FIXTURES / "cases.json").read_bytes())
    default = next(c for c in original["cases"] if c["id"] == record["after_expected_from"])
    case.update(kind="real_build", default_output=True, expected=default["expected"])
    platform_key = "windows" if os.name == "nt" else "posix"
    amendment, amendment_identity = reviewed_buildemit_location(record, bound)
    case["export_c"] = amendment["products"][platform_key]["after"]
    return effective, {"record": identity, "ids": [case["id"]], "live_replay": True,
                       "source_bytes_unchanged": True,
                       "prior_standalone_c": record["prior_standalone_c"][platform_key],
                       "expected_standalone_c": case["export_c"],
                       "panic_location_amendment": amendment_identity}


def read_probe_arguments(path):
    data = path.read_bytes()
    result = []
    while data:
        if len(data) < 4:
            raise ValueError("truncated probe argument length")
        size = struct.unpack("<I", data[:4])[0]
        if len(data) < 4 + size:
            raise ValueError("truncated probe argument")
        result.append(data[4:4 + size].decode("utf-8", errors="strict"))
        data = data[4 + size:]
    return result


def checked_environment(directory, zig_home, caches, temporary_name="temporary"):
    temporary = directory / temporary_name
    temporary.mkdir()
    (temporary / "neighbor.txt").write_bytes(NEIGHBOR)
    program_cache = directory / "program-cache"
    program_cache.mkdir()
    return {
        "YAVO_HOME": str(zig_home), "YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1",
        "YAVO_CACHE_DIR": str(program_cache), "YAVO_NO_PCH": "1", "YAVO_CC": "",
        "ZIG_GLOBAL_CACHE_DIR": str(caches / "global"),
        "ZIG_LOCAL_CACHE_DIR": str(caches / "local"),
        "TMPDIR": str(temporary), "TEMP": str(temporary), "TMP": str(temporary),
    }


def check_streams(record, out, err, expected, case):
    failures = []
    if not completed(record, expected["exit"]):
        failures.append("exit/launch/timeout")
    if out != expected["stdout"].encode("utf-8"):
        failures.append("stdout bytes")
    stderr = expected["stderr"]
    if stderr == "empty":
        if err:
            failures.append("stderr expected empty")
    elif stderr == "nonempty":
        if not err:
            failures.append("stderr expected diagnostic")
    elif err != stderr.encode("utf-8"):
        failures.append("stderr bytes")
    for value in case.get("stderr_contains", []):
        if value.encode("utf-8") not in err:
            failures.append("missing diagnostic fragment: " + value)
    for value in case.get("stderr_contains_hex", []):
        if bytes.fromhex(value) not in err:
            failures.append("backend raw stream bytes")
    return failures


def verify_backend_arguments(values, case, directory, output):
    failures = []
    if len(values) < 2 or values[1] != "cc":
        return ["backend program/cc argv"]
    arguments = values[2:]
    required = ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK"]
    required += ["-O2", "-s"] if case["backend_flags"] == "release" else ["-O0", "-g"]
    for value in required:
        if arguments.count(value) != 1:
            failures.append("backend flag count: " + value)
    remaining = list(arguments)
    for value in required:
        if value in remaining:
            remaining.remove(value)
    try:
        at = remaining.index("-o")
        output_arg = remaining[at + 1]
        del remaining[at:at + 2]
        include = None
        if "-I" in remaining:
            at = remaining.index("-I")
            include = remaining[at + 1]
            del remaining[at:at + 2]
        if len(remaining) != 1:
            failures.append("unexpected backend argv")
        else:
            c_file = Path(remaining[0])
            if not c_file.is_absolute() or c_file.name != "main.c":
                failures.append("backend generated C identity")
            if c_file.parent.parent != directory / "temporary":
                failures.append("backend C temporary parent")
            if include is not None and Path(include) != c_file.parent:
                failures.append("backend include parent")
            actual_output = (directory / output_arg).resolve()
            if case["arguments"][0] == "run":
                if actual_output != c_file.parent / ("program" + EXE):
                    failures.append("run temporary output identity")
            elif actual_output != output.resolve():
                failures.append("build requested output identity")
    except (ValueError, IndexError):
        failures.append("backend missing output operands")
    return failures


def inspect_cleanup(directory, expected, temporary_name="temporary"):
    temporary = directory / temporary_name
    failures = []
    if (temporary / "neighbor.txt").read_bytes() != NEIGHBOR:
        failures.append("pre-existing temporary neighbor changed")
    residual = sorted(str(p.relative_to(temporary)) for p in temporary.rglob("*") if p.name != "neighbor.txt")
    if expected == "clean":
        if residual:
            failures.append("temporary residue")
    else:
        direct = [p for p in temporary.iterdir() if p.name != "neighbor.txt"]
        if len(direct) != 1 or not direct[0].is_dir():
            failures.append("unexpected cleanup-failure directory inventory")
        else:
            children = list(direct[0].iterdir())
            if (len(children) != 1 or children[0].name != "unexpected-probe-file"
                    or children[0].read_bytes() != b"retain me\n"):
                failures.append("known files not removed or unexpected file changed")
    if any((directory / "program-cache").iterdir()):
        failures.append("unexpected program-cache write")
    return failures, residual


def materialize(case, directory, manifest, probe, version, bound, zig_home, caches):
    directory.mkdir(parents=True)
    sources = directory / manifest["source_directory"]
    sources.mkdir()
    copied = {}
    for name in ("main.yv", "utility.yv", "syntax.yv", "unsupported.yv", "missing_module.yv"):
        path = sources / name
        path.write_bytes((FIXTURES / name).read_bytes())
        copied[name] = bind(bound, path)
    (sources / "invalid-utf8.yv").write_bytes(b"\xff\n")
    bind(bound, sources / "invalid-utf8.yv")
    output = directory / (("main" if case.get("default_output") else manifest["output_name"]) + EXE)
    output_directory = directory / "output-directory"
    output_directory.mkdir()
    tokens = {
        "@source": str(Path(manifest["source_directory"]) / "main.yv"),
        "@source_normalized": manifest["source_directory"] + "/./main.yv",
        "@module": str(Path(manifest["source_directory"]) / "utility.yv"),
        "@syntax": str(Path(manifest["source_directory"]) / "syntax.yv"),
        "@unsupported": str(Path(manifest["source_directory"]) / "unsupported.yv"),
        "@missing_module": str(Path(manifest["source_directory"]) / "missing_module.yv"),
        "@invalid_utf8": str(Path(manifest["source_directory"]) / "invalid-utf8.yv"),
        "@missing": "not-present.yv", "@output": output.name, "@other_output": "second-output" + EXE,
        "@source_alias": "source-alias.yv", "@emitted": "generated.c",
        "@missing_output": str(Path("missing parent") / ("program" + EXE)),
        "@output_directory": output_directory.name,
    }
    overrides = checked_environment(directory, zig_home, caches, case.get("temporary_name", "temporary"))
    setup = case.get("setup", "normal")
    if setup == "existing_output":
        output.write_bytes(OLD_OUTPUT)
    if setup in ("entry_hardlink", "module_hardlink", "entry_symlink"):
        source = sources / ("utility.yv" if setup == "module_hardlink" else "main.yv")
        alias = directory / tokens["@source_alias"]
        if setup == "entry_symlink":
            alias.symlink_to(source)
        else:
            os.link(source, alias)
    if setup == "missing_temp":
        root = str(directory / "missing temporary" / "not-created")
        overrides.update(TMPDIR=root, TEMP=root, TMP=root)
    if setup == "empty_temp":
        overrides.update(TMPDIR="", TEMP="", TMP="")
    if setup == "relative_temp":
        root = case["temporary_name"]
        overrides.update(TMPDIR=root, TEMP=root, TMP=root)
    if case["kind"] == "probe_backend" or setup in ("missing_backend", "unexecutable_backend"):
        if setup == "fallback_home":
            home = directory / "fallback home 家"
            overrides["HOME" if os.name != "nt" else "USERPROFILE"] = str(home)
            overrides.pop("YAVO_HOME")
            tool_home = home / ".yavo"
        else:
            tool_home = directory / "tool home 后端"
            overrides["YAVO_HOME"] = str(tool_home)
        target = tool_home / "toolchains" / ("zig-" + host_key() + "-" + version) / ("zig" + EXE)
        target.parent.mkdir(parents=True)
        if case["kind"] == "probe_backend":
            shutil.copyfile(probe, target)
            target.chmod(0o700)
            bind(bound, target)
            overrides["YAVO_DRIVER_PROBE_MODE"] = case["probe_mode"]
        elif setup == "unexecutable_backend":
            target.write_bytes(b"This is not a native executable.\n")
            target.chmod(0o700)
            bind(bound, target)
    overrides.update(case.get("environment", {}))
    arguments = [tokens.get(value, value) for value in case["arguments"]]
    return arguments, overrides, output, copied


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, default=ROOT / "compiler/target/ci/selfhost")
    parser.add_argument("--candidate", type=Path, help="preliminary only: no final-stage identity claim")
    parser.add_argument("--case", action="append", default=[], help="preliminary candidate only")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-driver")
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()
    if args.case and args.candidate is None:
        parser.error("--case is allowed only for preliminary candidate checks")
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    if sys.platform not in EXPECTED_PLATFORM_COUNTS:
        parser.error("driver gate supports the three declared native CI platforms")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    bound = {}
    caches = None
    report = {
        "schema": "yavo-selfhost-driver-acceptance/1", "status": "running", "work": str(work),
        "scope": "preliminary candidate" if args.candidate else "ordinary native build/run, not complete SH-3",
        "formal": args.candidate is None, "platform": sys.platform, "machine": platform.machine(),
        "commands": [], "cases": [], "checks": [], "excluded": [],
        "tokens": None, "cost": None, "compile_p50_seconds": None,
    }
    def checkpoint():
        save(work / "receipt.json", report)
        save(output / "receipt.json", report)
    def command(label, arguments, cwd, overrides, stdin=None, timeout=None):
        record, out, err = execution.execute(arguments, work / "commands" / label, cwd,
                                              environment, overrides, timeout or args.timeout, stdin=stdin)
        report["commands"].append({"id": label, **record})
        checkpoint()
        return record, out, err
    def check(name, passed, **detail):
        report["checks"].append({"id": name, "passed": bool(passed), **detail})
        checkpoint()
        if not passed:
            raise ValueError("required check failed: " + name)
    try:
        manifest = frozen_inputs(bound)
        manifest, historical = promote_historical_driver(manifest, bound)
        report["historical_language_promotions"] = historical
        check("explicit_historical_language_promotions", True, **historical)
        manifest, json_oracle, promotions = promote_driverjson(manifest, "driver49", bound)
        report["driver_json_promotions"] = promotions
        check("explicit_driver_json_promotions", True, **promotions)
        manifest, export_promotion = promote_buildemit(manifest, bound)
        report["build_export_promotion"] = export_promotion
        check("explicit_build_export_promotion", True, **export_promotion)
        supplemental = supplemental_inputs(bound)
        supplemental_ids = {case["id"] for case in supplemental}
        report["primary_frozen_cases"] = len(manifest["cases"])
        report["supplemental_regressions"] = len(supplemental)
        for source in (Path(__file__), ROOT / "tools/ci/csv_support.py", ROOT / "selfhost/embed_runtime.py",
                       ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock"):
            bind(bound, source)
        version = lock_version()
        bootstrap = None
        if args.candidate:
            drivers = [("candidate", args.candidate.resolve())]
            bind(bound, drivers[0][1])
            zig = installed_zig(version)
        else:
            drivers, bootstrap = bootstrap_drivers(args.bootstrap_output, bound)
            report["bootstrap"] = bootstrap
            zig = Path(bootstrap["zig"]["path"])
        bind(bound, zig)
        expected_layout = "zig-" + host_key() + "-" + version
        if zig.parent.name != expected_layout or zig.parent.parent.name != "toolchains":
            raise ValueError("native driver gate requires the actual pinned installation layout")
        zig_home = zig.parent.parent.parent
        environment = dict(os.environ)
        for name in ("YAVO_HOME", "YAVO_CC", "YAVO_CACHE_TRACE", "YAVO_DRIVER_PROBE_MODE"):
            environment.pop(name, None)
        caches = work / "zig-caches"
        for name in ("global", "local"):
            (caches / name).mkdir(parents=True)
        version_record, out, _ = command("locked-zig-version", [zig, "version"], work, {})
        check("locked_zig", completed(version_record) and out.strip() == version.encode(),
              binary=bind(bound, zig), version=version)
        embed_record, _, _ = command("embedded-runtime-freshness",
                                     [sys.executable, ROOT / "selfhost/embed_runtime.py", "--check"], ROOT, {})
        check("embedded_runtime_freshness", completed(embed_record))
        probe = work / ("native-probe" + EXE)
        probe_command = [zig, "cc", "-std=c17", "-O2", FIXTURES / "native_probe.c", "-o", probe]
        if os.name == "nt":
            probe_command.append("-municode")
        probe_record, _, _ = command("probe-build", probe_command, work, {
            "ZIG_GLOBAL_CACHE_DIR": str(caches / "global"), "ZIG_LOCAL_CACHE_DIR": str(caches / "local")})
        check("native_probe_build", completed(probe_record) and probe.is_file())
        bind(bound, probe)
        probe_record, out, err = command("probe-independent-control",
                                         [probe, *manifest["probe_control_arguments"]], work,
                                         {"YAVO_DRIVER_PROBE_MODE": "control"})
        probe_argv = read_probe_arguments(work / "child-argv.bin")
        check("native_probe_independent_argv_control",
              completed(probe_record) and not out and not err
              and probe_argv[1:] == manifest["probe_control_arguments"], arguments=probe_argv[1:])
        selected = []
        for case in manifest["cases"] + supplemental:
            if sys.platform not in case["platforms"]:
                report["excluded"].append({"id": case["id"], "reason": "frozen POSIX-only case"})
            elif not args.case or case["id"] in args.case:
                selected.append(case)
        if args.case and set(args.case) != {case["id"] for case in selected}:
            raise ValueError("unknown or inapplicable requested preliminary case")
        if not args.case and len(selected) != EXPECTED_PLATFORM_COUNTS[sys.platform] + len(supplemental):
            raise ValueError("applicable frozen case count differs")
        copies = []
        for label, compiler in drivers:
            destination = work / "compiler copies 编译器" / label / ("yavo selfhost" + EXE)
            destination.parent.mkdir(parents=True)
            shutil.copyfile(compiler, destination)
            destination.chmod(0o700)
            identity = bind(bound, destination)
            if identity["sha256"] != digest(compiler):
                raise ValueError("compiler copy changed bytes")
            copies.append((label, destination))
        report["drivers"] = [{"id": label, **bind(bound, path)} for label, path in copies]
        for label, compiler in copies:
            for case in selected:
                directory = work / "cases" / label / case["id"]
                arguments, overrides, binary, sources = materialize(
                    case, directory, manifest, probe, version, bound, zig_home, caches)
                stdin = manifest["stdin"].encode() if case["kind"] == "real_run" else None
                record, out, err = command(label + "-" + case["id"], [compiler, *arguments],
                                          directory, overrides, stdin=stdin)
                if case.get("promotion"):
                    frontend = {"exit": 0, "document": case["expected"]["document"], "stderr": ""}
                    failures = json_oracle.check_output(frontend, out, err, record["exit_code"])
                    failures += check_streams(record, b"", err, case["expected"], case)
                else:
                    failures = check_streams(record, out, err, case["expected"], case)
                row = {"id": case["id"], "driver": label, "kind": case["kind"],
                       "command": record, "sources": sources, "expected": case["expected"],
                       "promotion": case.get("promotion"),
                       "historical_promotion": case.get("historical_promotion"),
                       "origin": "explicit_driverjson81_promotion" if case.get("promotion") else
                       "explicit_buildemit83_promotion" if "export_c" in case else
                       "explicit_historical_language_promotion" if case.get("historical_promotion") else
                       "supplemental_regression" if case["id"] in supplemental_ids else "primary_frozen"}
                if case["kind"] == "real_build" and completed(record):
                    if not binary.is_file():
                        failures.append("build did not create executable")
                    else:
                        row["binary"] = bind(bound, binary)
                        child_record, child_out, child_err = command(
                            label + "-" + case["id"] + "-program", [binary], directory, overrides,
                            stdin=manifest["stdin"].encode())
                        row["program"] = child_record
                        failures += check_streams(child_record, child_out, child_err,
                                                  case["expected"]["program"], {})
                if "export_c" in case and completed(record):
                    generated = directory / arguments[-1]
                    standalone = directory / "standalone.c"
                    emit, emit_out, emit_err = command(
                        label + "-" + case["id"] + "-standalone",
                        [compiler, "emit-c", arguments[1], "-o", standalone], directory, overrides)
                    if (not completed(emit) or emit_out or emit_err or not standalone.is_file()
                            or not generated.is_file() or generated.is_symlink()):
                        failures.append("build C export or standalone emit-c missing")
                    else:
                        row["generated_c"] = bind(bound, generated)
                        row["standalone_c"] = bind(bound, standalone)
                        if (generated.read_bytes() != standalone.read_bytes()
                                or any(row["generated_c"][k] != v for k, v in case["export_c"].items())):
                            failures.append("build C export differs from standalone or frozen C")
                if case["kind"] == "probe_backend":
                    path = directory / "backend-argv.bin"
                    if not path.is_file():
                        failures.append("probe backend did not run")
                    else:
                        values = read_probe_arguments(path)
                        row["backend_argv"] = values
                        failures += verify_backend_arguments(values, case, directory, binary)
                        bind(bound, path)
                if case["kind"] == "emit" and completed(record):
                    generated = directory / "generated.c"
                    if not generated.is_file() or not generated.stat().st_size:
                        failures.append("emit-c did not create nonempty C")
                    else:
                        row["generated_c"] = bind(bound, generated)
                if case["expected"].get("old_output") == "unchanged":
                    if not binary.is_file() or binary.read_bytes() != OLD_OUTPUT:
                        failures.append("frontend failure altered existing output")
                cleanup_failures, residue = inspect_cleanup(directory, case["expected"]["temp"],
                                                           case.get("temporary_name", "temporary"))
                failures += cleanup_failures
                for item in sources.values():
                    if digest(item["path"]) != item["sha256"]:
                        failures.append("source bytes changed")
                row.update(passed=not failures, failures=failures, temporary_residue=residue)
                report["cases"].append(row)
                checkpoint()
                print(label + "/" + case["id"] + ": " + ("PASS" if not failures else "FAIL " + repr(failures)),
                      flush=True)
        if bootstrap is not None:
            stage2 = next(path for label, path in copies if label == "stage2")
            directory = work / "ordinary self build 自举"
            directory.mkdir()
            overrides = checked_environment(directory, zig_home, caches)
            source = Path(bootstrap["bundle"]["path"])
            rebuilt = directory / ("rebuilt-selfhost" + EXE)
            record, out, err = command("ordinary-build-self",
                                      [stage2, "build", source, "-o", rebuilt, "--release"],
                                      directory, overrides, timeout=max(args.timeout, 600))
            check("ordinary_stage2_builds_compiler",
                  completed(record) and rebuilt.is_file() and not out, command=record)
            bind(bound, rebuilt)
            generated = directory / "rebuilt-fixed-point.c"
            record, out, err = command("ordinary-rebuilt-emit",
                                      [rebuilt, "emit-c", source, "-o", generated], directory, overrides,
                                      timeout=max(args.timeout, 120))
            check("ordinary_rebuilt_emits_fixed_point_c", completed(record) and not out and not err
                  and generated.is_file() and generated.read_bytes() == Path(bootstrap["fixed_c"]).read_bytes(),
                  command=record)
            bind(bound, generated)
            record, out, err = command("ordinary-rebuilt-run",
                                      [rebuilt, "run", FIXTURES / "main.yv"], directory, overrides,
                                      stdin=manifest["stdin"].encode())
            wanted = next(case["expected"] for case in manifest["cases"] if case["id"] == "run_debug_stdio")
            failures = check_streams(record, out, err, wanted, {})
            clean, residue = inspect_cleanup(directory, "clean")
            check("ordinary_rebuilt_runs_program", not failures and not clean,
                  failures=failures + clean, temporary_residue=residue, command=record)
        changed = [name for name, value in bound.items()
                   if not Path(name).is_file() or digest(name) != value]
        check("inputs_unchanged_during_run", not changed, changed=changed)
        report["passed"] = sum(case["passed"] for case in report["cases"])
        report["failed"] = sum(not case["passed"] for case in report["cases"])
        report["applicable_cases_per_driver"] = len(selected)
        report["driver_count"] = len(copies)
        report["case_count"] = len(report["cases"])
        report["kind_counts"] = dict(Counter(case["kind"] for case in report["cases"]))
        check("complete_case_inventory", len(report["cases"]) == len(selected) * len(copies))
        report["status"] = ("preliminary_passed" if args.candidate else "passed") if report["failed"] == 0 else "failed"
    except Exception as error:
        report["status"] = "failed"
        report["error"] = repr(error)
        print("FAIL: " + repr(error), flush=True)
    finally:
        # The portable evidence packer refuses symlinks. Preserve their exact
        # spelling/target after execution, then remove only these test-created
        # links; the linked source bytes remain bound and available.
        removed_links = []
        for path in work.rglob("*"):
            if path.is_symlink():
                removed_links.append({"path": str(path), "target": os.readlink(path),
                                      "removed_after_execution": True})
                path.unlink()
        report["materialized_symlinks"] = removed_links
        if caches is not None and caches.exists():
            try:
                shutil.rmtree(caches)
                report["zig_cache_cleanup"] = {"status": "removed", "path": str(caches)}
            except OSError as error:
                report["status"] = "failed"
                report["zig_cache_cleanup"] = {"status": "failed", "path": str(caches), "error": repr(error)}
        report["input_identities"] = bound
        measurements = [record["peak_process_memory_bytes"] for record in report["commands"]]
        report["resources"] = {
            "commands": len(measurements), "commands_with_rss": sum(value is not None for value in measurements),
            "max_observed_child_rss_bytes": max((value for value in measurements if value is not None), default=None),
            "scope": "wait4 waited-child RSS on POSIX; not simultaneous process-tree RSS; no P50 or token/cost claim",
        }
        checkpoint()
    print(json.dumps({key: report.get(key) for key in
                      ("status", "formal", "case_count", "passed", "failed", "applicable_cases_per_driver", "error")},
                     ensure_ascii=False), flush=True)
    print("Receipt: " + str(output / "receipt.json"), flush=True)
    return 0 if report["status"] in ("passed", "preliminary_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

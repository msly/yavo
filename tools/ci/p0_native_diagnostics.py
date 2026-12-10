"""Original P0 multisets plus exact, independently frozen Full103 dispositions.

This is a pure reader. It never runs the historical compiler or derives an
expectation from a candidate. Every historical stdout/stderr byte is retained.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

import csv_support as support
import runtime_retirement as shared

ROOT = support.ROOT
CONTRACT = ROOT / "tools/ci/p0_native_contract.json"
REFERENCE = ROOT / "tools/ci/p0_native_reference"
CONTRACT_SHA256 = "d869e5f982e2e2ac492656c05155a2fc3d322b76d534e5e54f5c26d178c4da90"
REFERENCE_SHA256 = "0ab2641afabe09a2a2e7a29463f07a440e8d47cbd3083b6c323650366a8f307c"
require = shared.require


def headers(raw):
    errors, warnings = [], []
    for line in raw.decode("utf-8").splitlines():
        if not line.startswith("//"):
            break
        line = line[2:].removeprefix(" ")
        for prefix, destination in (("expect-error:", errors), ("expect-warning:", warnings)):
            if line.startswith(prefix):
                value = line[len(prefix):].strip()
                require(re.fullmatch(r"[EWU][0-9]{4} [1-9][0-9]*:[1-9][0-9]*", value) is not None,
                        "original P0 diagnostic header")
                destination.append(value)
    return {"exit": 1 if errors else 0, "errors": sorted(errors), "warnings": sorted(warnings)}, errors


def vector(record, out):
    require(type(record["exit_code"]) is int and record["exit_code"] in (0, 1)
            and record["timed_out"] is False and record["launch_error"] is None,
            "P0 diagnostic completion")
    document = json.loads(out.decode("utf-8", errors="strict"))
    require(isinstance(document, dict) and document.get("schema") == "yavo-diagnostics/p0"
            and document.get("frontend") == "selfhost" and document.get("diagnostic_mode") == "first-error",
            "P0 selfhost first-error document")
    rows = document.get("diagnostics")
    require(isinstance(rows, list), "P0 diagnostic array")
    errors, warnings = [], []
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("code"), str)
                and re.fullmatch(r"[EWU][0-9]{4}", row["code"]) is not None,
                "P0 diagnostic code")
        warning = row["code"].startswith("W")
        require(row.get("severity") == ("WARNING" if warning else "ERROR"), "P0 diagnostic severity")
        require(type(row.get("line")) is int and row["line"] > 0
                and type(row.get("column")) is int and row["column"] > 0, "P0 diagnostic primary coordinates")
        primary = row.get("primary")
        require(isinstance(primary, dict) and primary.get("line") == row["line"]
                and primary.get("column") == row["column"], "P0 coherent primary coordinates")
        (warnings if warning else errors).append(f'{row["code"]} {row["line"]}:{row["column"]}')
    require(type(document.get("error_count")) is int and document["error_count"] == len(errors)
            and type(document.get("warning_count")) is int and document["warning_count"] == len(warnings),
            "P0 complete diagnostic counts")
    require(record["exit_code"] == (1 if errors else 0), "P0 errors determine check exit")
    return {"exit": record["exit_code"], "errors": sorted(errors), "warnings": sorted(warnings)}


def accepted(case, historical):
    """The sole repaired category comes from the retained original source header."""
    if case["entry"] == "compiler/tests/p0/errors_box.yv":
        require(case["header_error_order"][0] == "E0102 22:23"
                and historical == {"exit": 1, "errors": ["U0001 22:23"], "warnings": []},
                "narrow original Box diagnostic restoration")
        return {"exit": 1, "errors": [case["header_error_order"][0]], "warnings": historical["warnings"]}
    return historical


def files():
    return [CONTRACT, *sorted(path for path in REFERENCE.rglob("*") if path.is_file())]


def inventory(bound):
    require(support.digest(CONTRACT) == CONTRACT_SHA256
            and support.digest(REFERENCE / "manifest.json") == REFERENCE_SHA256,
            "immutable P0 original and historical reference manifests")
    manifest = json.loads(CONTRACT.read_bytes())
    reference = json.loads((REFERENCE / "manifest.json").read_bytes())
    require(manifest["schema"] == "yavo-p0-original-diagnostics/1"
            and reference["schema"] == "yavo-p0-diagnostic-reference/1"
            and manifest["source_commit"] == reference["source_commit"] == shared.REVISION
            and manifest["candidate_output_used"] is reference["candidate_output_used"] is False,
            "independent P0 diagnostic provenance")
    require(manifest["reference"] == {"file": "p0_native_reference/manifest.json", "sha256": REFERENCE_SHA256},
            "bound P0 historical reference")
    qualification = reference["qualification"]
    require(qualification["schema"] == "yavo-selfhost-bootstrap/1" and qualification["status"] == "passed"
            and qualification["validation_tier"] == "full-fixtures"
            and qualification["reference_mode"] == "frozen-fixtures" and qualification["self_hosted"] is True
            and qualification["total"] == qualification["passed"] == 2241 and qualification["failed"] == 0
            and qualification["checks_passed"] == 14 and qualification["checks_failed"] == qualification["checks_skipped"] == 0
            and qualification["stage2_sha256"] == qualification["stage3_sha256"] == reference["reference_compiler"]["sha256"]
            and qualification["stage2_c"] == qualification["stage3_c"], "frozen qualified Full103 provenance")
    wanted_entries = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "compiler/tests/p0").glob("*.yv"))]
    require(len(wanted_entries) == 113 and [r["entry"] for r in manifest["cases"]] == wanted_entries
            and [r["entry"] for r in reference["cases"]] == wanted_entries, "all 113 original P0 diagnostic inputs")
    raw_files = {"manifest.json", reference["initial_header_projection"]["file"]}
    def retained(row):
        path = REFERENCE / row["file"]
        require(path.resolve().is_relative_to(REFERENCE.resolve()) and not path.is_symlink()
                and path.stat().st_size == row["bytes"] and support.digest(path) == row["sha256"],
                "frozen P0 reference bytes")
        raw_files.add(row["file"])
        return path.read_bytes()
    initial = json.loads(retained(reference["initial_header_projection"]))
    require(initial["cases"] and len(initial["cases"]) == 113, "retained initial header-only projection")
    kinds = {}
    for case, old, first in zip(manifest["cases"], reference["cases"], initial["cases"]):
        source = ROOT / case["entry"]
        require(case["source"] == {"path": case["entry"], "bytes": source.stat().st_size, "sha256": support.digest(source)}
                and case["source"] == first["source"], "original P0 source identity")
        original, order = headers(source.read_bytes())
        require(case["original"] == first["original"] == original and case["header_error_order"] == order
                and case["id"] == old["id"] == re.sub(r"[^A-Za-z0-9_.-]+", "_", case["entry"]),
                "original exact Rust multiset and declaration order")
        out, err = retained(old["stdout"]), retained(old["stderr"])
        historical = vector({"exit_code": old["exit_code"], "timed_out": False, "launch_error": None}, out)
        require(historical == old["observed"] and err == b"", "old raw diagnostic derivation")
        require(old["argv"] == [reference["reference_compiler"]["path"], "check", "/repo/" + case["entry"], "--json-diagnostics"]
                and old["cwd"] == "/repo/compiler" and old["stdin"] == {"kind": "devnull"}
                and old["environment"] == {"PATH": "", "YAVO_NO_CACHE": "1", "YAVO_ALLOC_CHECK": "1"}
                and old["timeout_seconds"] == 30, "independent old P0 invocation protocol")
        require(case["accepted"] == accepted(case, historical), "source-exact accepted vector from independent reference")
        projection = {"exit": original["exit"], "errors": order[:1], "warnings": original["warnings"]}
        if case["entry"].endswith("/errors_box.yv"):
            kind = "restored-original-box-with-historical-warning-disposition"
        elif historical != projection:
            kind = "accepted-full103-diagnostic-disposition"
        elif projection != original:
            kind = "source-first-error-projection"
        else:
            kind = None
        disposition = case.get("disposition")
        require((disposition is None) == (kind is None), "explicit diagnostic disposition inventory")
        if kind:
            require(disposition["kind"] == kind and disposition["reference_id"] == case["id"]
                    and disposition["first_error_projection"] is (len(order) > 1)
                    and isinstance(disposition["reason"], str) and bool(disposition["reason"]), "precise diagnostic disposition")
            kinds[kind] = kinds.get(kind, 0) + 1
    require({p.relative_to(REFERENCE).as_posix() for p in REFERENCE.rglob("*") if p.is_file()} == raw_files,
            "complete 113 historical stdout/stderr inventory")
    require(manifest["counts"] == {"sources": 113, "first_error_sources": 40, "dispositions": kinds,
            "accepted_full103_diagnostic_sources": 22, "restored_box_warning_dispositions": 1}
            and kinds == {"restored-original-box-with-historical-warning-disposition": 1,
                "accepted-full103-diagnostic-disposition": 22, "source-first-error-projection": 19},
            "separate historical diagnostic dispositions")
    for path in [*files(), Path(__file__).resolve()]:
        shared.bind(bound, path)
    return manifest


def matches(case, record, out, err):
    actual = vector(record, out)
    require(err == b"" and actual == case["accepted"], case["entry"] + " exact accepted diagnostic multiset: " + repr(actual))
    document = json.loads(out)
    require(document.get("file") == str(ROOT / case["entry"])
            and document.get("source_sha256") == case["source"]["sha256"], "P0 checked original source identity")
    return actual

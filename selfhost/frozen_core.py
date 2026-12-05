#!/usr/bin/env python3
"""Check stage2 against the frozen original corpus and every positive frontend fixture."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
import bootstrap
import subset_sweep as sweep


# Preserve the 61b17c4 corpus baseline, including every file and its reference classification.
ORIGINAL_MANIFEST_SHA256 = "a6fef66afce2c2e2d87c6a7df3cd5b98e5bb33f41516c4e945db88931d5669b0"


def matches(observed, accepted):
    if accepted:
        return observed["exit"] == 0
    return observed["exit"] == 1 and observed["code"] is not None


def check_originals(compiler, manifest):
    if sweep.sha256(manifest) != ORIGINAL_MANIFEST_SHA256:
        raise ValueError("frozen original corpus inventory changed")
    rows = []
    for source, case in sweep.inventory(manifest):
        expected = case["stage0_accepted"]
        if type(expected) is not bool or not case.get("sha256"):
            raise ValueError("original corpus requires a classification and source hash: " + case["path"])
        actual = sweep.check(compiler, source)
        rows.append({"path": case["path"], "sha256": case["sha256"], "expected_accept": expected,
                     "selfhost": actual, "passed": matches(actual, expected)})
    return rows


def check_positive_fixtures(compiler, manifest, directory):
    rows = []
    for case in bootstrap.validate_cases(manifest.read_bytes()):
        if case["kind"] not in ("run", "panic"):
            continue
        source = bootstrap.SELFHOST / "tests" / case["file"]
        row = {"id": case["id"], "file": case["file"], "kind": case["kind"], "sha256": sweep.sha256(source)}
        if "source_prefix" in case:
            prefix = bootstrap.prefix_path(case)
            data = prefix.read_bytes() + source.read_bytes()
            source = directory / "input.yv"
            source.write_bytes(data)
            row.update(source_prefix=case["source_prefix"], prefix_sha256=sweep.sha256(prefix), assembled_sha256=sweep.sha256(source))
        actual = sweep.check(compiler, source)
        row.update(selfhost=actual, passed=matches(actual, True))
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selfhost", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    compiler = args.selfhost.resolve()
    tests = bootstrap.SELFHOST / "tests"
    originals = tests / "original-corpus.json"
    fixtures = tests / "cases.json"
    inputs = {str(p): sweep.sha256(p) for p in (compiler, originals, fixtures)}
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        reports = {"originals": check_originals(compiler, originals),
                   "positive_fixtures": check_positive_fixtures(compiler, fixtures, Path(tmp))}
    failed = [r.get("id") or r["path"] for rows in reports.values() for r in rows if not r["passed"]]
    passed = not failed and all(sweep.sha256(Path(p)) == digest for p, digest in inputs.items())
    summary = {k: {"total": len(rows), "passed": sum(r["passed"] for r in rows)} for k, rows in reports.items()}
    report = {"schema": "yavo-frozen-core-corpus/1", "passed": passed, "reference_mode": "frozen-fixtures",
              "inputs": inputs, "summary": summary, "failures": failed, **reports}
    bootstrap.save(args.output / "frozen-corpus.json", report)
    print(json.dumps({"passed": passed, "summary": summary, "failures": failed}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

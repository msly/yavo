#!/usr/bin/env python3
"""Use the actual final bootstrap compiler for the unchanged original corpus."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import selfhost_driver as producer

ROOT = Path(__file__).resolve().parents[2]


def annotate(stage, code):
    # GitHub's public job annotation must never contain paths, input, or stderr.
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error title=Yavo Core sweep::stage={stage} exit={code}", flush=True)


def sweep(stage, argv):
    try:
        code = subprocess.call(argv, cwd=ROOT)
    except OSError:
        annotate(stage, 1)
        raise
    if code:
        annotate(stage, code)
    return code


def prepare(output):
    receipt = json.loads((output / "receipt.json").read_bytes())
    if receipt["status"] != "passed":
        raise RuntimeError("core sweep requires a passing fixed point")
    suffix = ".exe" if sys.platform == "win32" else ""
    compiler = Path(receipt["work"]) / "stages/stage2" / ("yavo-selfhost" + suffix)
    frozen = producer.reference_mode(receipt) == "frozen-fixtures"
    if frozen:
        if receipt.get("validation_tier") == "full-fixtures":
            producer.bootstrap_drivers(output, {})
        if producer.digest(compiler) != receipt["stages"]["stage2_sha256"]:
            raise ValueError("corpus sweep requires the bootstrap's actual stage2")
    return receipt, compiler, frozen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--analyzer", type=Path,
                        help="current Rust analyzer when bootstrap used a preserved historical stage0")
    args = parser.parse_args()
    try:
        receipt, compiler, frozen = prepare(args.bootstrap_output)
    except Exception:
        annotate("precondition", 1)
        raise
    if frozen:
        if args.analyzer is not None:
            parser.error("--analyzer requires a live reference bootstrap")
        result = sweep("frozen-corpus", [sys.executable, str(ROOT / "selfhost/frozen_core.py"),
                                         "--selfhost", str(compiler), "--output", str(args.bootstrap_output)])
        if result:
            return result
        return sweep("backend-gaps", [sys.executable, str(ROOT / "selfhost/reference_backend_gaps.py"),
                                      "--selfhost-only", "--selfhost", str(compiler),
                                      "--json", str(args.bootstrap_output / "reference-backend-gaps.json")])
    output = args.bootstrap_output / "subset-sweep.json"
    command = [sys.executable, str(ROOT / "selfhost/subset_sweep.py"),
                            "--selfhost", str(compiler),
                            "--stage0", receipt["inputs"]["stage0"]["path"],
                            "--corpus", str(ROOT / "selfhost/tests/original-corpus.json"),
                            "--json", str(output)]
    if args.analyzer is not None:
        command += ["--analyzer", str(args.analyzer.resolve())]
    result = subprocess.call(command, cwd=ROOT)
    if result:
        return result
    analyzer = args.analyzer.resolve() if args.analyzer is not None else receipt["inputs"]["stage0"]["path"]
    result = subprocess.call([sys.executable, str(ROOT / "selfhost/calibrate_subset.py"),
                              "--analyzer", str(analyzer), "--selfhost", str(compiler),
                              "--json", str(args.bootstrap_output / "profile-calibration.json")], cwd=ROOT)
    if result:
        return result
    # Keep known reference C-backend defects separate from ordinary dual-compiler
    # contracts. The gap gate requires the specific reference failure and runs
    # the selfhost program against its independently frozen output in both modes.
    return subprocess.call([sys.executable, str(ROOT / "selfhost/reference_backend_gaps.py"),
                            "--stage0", receipt["inputs"]["stage0"]["path"],
                            "--selfhost", str(compiler),
                            "--json", str(args.bootstrap_output / "reference-backend-gaps.json")], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())

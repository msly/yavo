#!/usr/bin/env python3
"""Use the actual final bootstrap compiler for the unchanged original corpus."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import selfhost_driver as producer

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--analyzer", type=Path,
                        help="current Rust analyzer when bootstrap used a preserved historical stage0")
    args = parser.parse_args()
    receipt = json.loads((args.bootstrap_output / "receipt.json").read_bytes())
    if receipt["status"] != "passed":
        raise RuntimeError("core sweep requires a passing fixed point")
    suffix = ".exe" if sys.platform == "win32" else ""
    compiler = Path(receipt["work"]) / "stages/stage2" / ("yavo-selfhost" + suffix)
    if producer.reference_mode(receipt) == "frozen-fixtures":
        if args.analyzer is not None:
            parser.error("--analyzer requires a live reference bootstrap")
        if receipt.get("validation_tier") == "full-fixtures":
            producer.bootstrap_drivers(args.bootstrap_output, {})
        if producer.digest(compiler) != receipt["stages"]["stage2_sha256"]:
            raise ValueError("corpus sweep requires the bootstrap's actual stage2")
        result = subprocess.call([sys.executable, str(ROOT / "selfhost/frozen_core.py"),
                                  "--selfhost", str(compiler), "--output", str(args.bootstrap_output)], cwd=ROOT)
        if result:
            return result
        return subprocess.call([sys.executable, str(ROOT / "selfhost/reference_backend_gaps.py"),
                                "--selfhost-only", "--selfhost", str(compiler),
                                "--json", str(args.bootstrap_output / "reference-backend-gaps.json")], cwd=ROOT)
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

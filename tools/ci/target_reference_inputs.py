#!/usr/bin/env python3
"""Bind target-contract fixtures locally and verify historical Rust inputs from Git."""
import hashlib
import json
from pathlib import Path
import subprocess

import selfhost_driver as driver

ROOT = driver.ROOT
# The original signed-off freezes include both behavioural fixtures and historical
# source hashes. Pin the entire record so neither list can silently lose a member.
SNAPSHOTS = {
    "buildtarget84": ("34bd95a2ddcbaac25eaa55217ec356c35740a1a325cea8346985ab1235e9ad11",
                      ("compiler/src/toolchain.rs",)),
    "runtarget85": ("66f86f137e2e9812cda745dd6aad5cd0406f6dcb97021fe0b9f3f583ad814409",
                    ("compiler/src/main.rs", "compiler/src/toolchain.rs")),
}


def load_freeze(suite, bound):
    freeze_path = suite / "freeze.json"
    freeze_sha, historical = SNAPSHOTS[suite.name]
    if driver.bind(bound, freeze_path)["sha256"] != freeze_sha:
        raise ValueError(f"changed historical freeze: {freeze_path}")
    freeze = json.loads(freeze_path.read_bytes())
    driver.bind(bound, Path(__file__))
    for name, expected in freeze["sha256"].items():
        if name in historical:
            continue
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT) or driver.bind(bound, path)["sha256"] != expected:
            raise ValueError(f"frozen input: {name}")
    return freeze


def main():
    records = []
    for suite, (freeze_sha, historical) in SNAPSHOTS.items():
        freeze = load_freeze(ROOT / "selfhost/tests" / suite, {})
        for name in historical:
            revision = freeze["baseline"]
            original = subprocess.check_output(["git", "cat-file", "blob", f"{revision}:{name}"],
                                               cwd=ROOT, timeout=30)
            actual = hashlib.sha256(original).hexdigest()
            if actual != freeze["sha256"][name]:
                raise ValueError(f"historical Rust source mismatch: {revision}:{name}")
            records.append({"suite": suite, "freeze_sha256": freeze_sha, "commit": revision,
                            "path": name, "bytes": len(original), "sha256": actual})
    receipt = {"schema": "yavo-target-reference-inputs/1", "status": "passed", "inputs": records}
    driver.save(ROOT / "compiler/target/ci/target-reference-inputs.json", receipt)
    print(f"Verified {len(records)} target-contract source bindings at their original Git commits.")


if __name__ == "__main__":
    main()

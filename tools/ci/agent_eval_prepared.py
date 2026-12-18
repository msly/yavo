#!/usr/bin/env python3
"""Replay the original prepared R6 packet without rebinding it to current CI tools."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PACKET = Path("experiments/docs-ab-2026-11-22-r6")
MANIFEST_SHA256 = "df25d59b110e1ba1b60d83d125fe868968d33498f2788bc63c0b1d69fd6ce25d"
ARCHIVED_INPUTS = {
    # Reuse the frozen copies already carried by the R6 packet.
    "docs/agent-api-index.md": str(PACKET / "docs/sources/agent-api-index.md"),
    "docs/agent-start.md": str(PACKET / "docs/sources/agent-start.md"),
    "tools/ci/agent_docs.py": str(PACKET / "archive/agent_docs-073003d.py"),
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def input_bytes(root, name):
    relative = Path(name)
    source = root / relative
    if relative.is_absolute() or ".." in relative.parts or source.is_symlink() or not source.resolve().is_relative_to(root):
        raise ValueError("unsafe prepared input path: " + name)
    return source.read_bytes()


def reconstruct(root, destination, *, manifest_sha256=MANIFEST_SHA256, archived_inputs=None):
    """Copy only independently hash-checked historical inputs to a fresh directory."""
    root, destination = root.resolve(), destination.resolve()
    archived_inputs = ARCHIVED_INPUTS if archived_inputs is None else archived_inputs
    manifest_name = str(PACKET / "prepared-manifest.json")
    raw = input_bytes(root, manifest_name)
    if digest(raw) != manifest_sha256:
        raise ValueError("original prepared manifest changed")
    manifest = json.loads(raw)
    if manifest.get("status") != "prepared_blocked" or not manifest.get("files"):
        raise ValueError("missing prepared input inventory")
    if not set(archived_inputs).issubset(manifest["files"]):
        raise ValueError("archive map names an input outside the original manifest")
    bound = {}
    for name, expected in manifest["files"].items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("unsafe prepared destination: " + name)
        source_name = archived_inputs.get(name, name)
        data = input_bytes(root, source_name)
        if digest(data) != expected:
            raise ValueError("prepared input changed: " + name)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        bound[name] = {"source": source_name, "sha256": expected, "bytes": len(data)}
    target = destination / manifest_name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    # This intentionally mutable file is outside the prepared manifest. The CI
    # replay accepts only the unconfigured template and cannot qualify a trial.
    config_name = str(PACKET / "EXECUTOR_CONFIG.json")
    config_raw = input_bytes(root, config_name)
    config = json.loads(config_raw)
    if any(config["provider"].get(field) is not None for field in ("requested_model", "expected_reported_model")) or config["freeze"].get("sha256") is not None:
        raise ValueError("prepared-only replay requires an unconfigured executor")
    (destination / config_name).write_bytes(config_raw)
    return {"prepared_manifest_sha256": digest(raw), "prepared_files": len(bound),
            "inputs": bound, "executor_config_sha256": digest(config_raw)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/agent-eval")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {"schema": "yavo-prepared-agent-eval-replay/1", "status": "failed",
              "participant_sessions": 0, "participant_deliveries": 0,
              "scope": "Original offline prepared packet replay; no runtime qualification or participant requests."}
    save(output / "prepared-replay.json", report)
    try:
        if (ROOT / PACKET / "evidence/frozen.json").exists() or list((ROOT / PACKET / "runs").glob("*/run.json")):
            raise ValueError("prepared-only packet contains runtime freeze or participant sessions")
        destination = Path(tempfile.mkdtemp(prefix="prepared-", dir=output))
        report.update(reconstruct(ROOT, destination))
        report["prepared_root"] = str(destination)
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "PYTHONPATH", "YAVO_TEST_REPO", "YAVO_TEST_EXECUTOR", "YAVO_TEST_LAB"):
            environment.pop(key, None)
        argv = [sys.executable, str(destination / "tools/ci/agent_eval.py"), "--output", str(output / "checks")]
        result = subprocess.run(argv, cwd=destination, env=environment, capture_output=True, timeout=600)
        for name, data in (("stdout", result.stdout), ("stderr", result.stderr)):
            (output / (name + ".txt")).write_bytes(data)
        report["command"] = {"argv": argv, "cwd": str(destination), "exit_code": result.returncode,
                             "stdout_sha256": digest(result.stdout), "stderr_sha256": digest(result.stderr)}
        receipt_raw = (output / "checks/receipt.json").read_bytes()
        receipt = json.loads(receipt_raw)
        report["receipt_sha256"] = digest(receipt_raw)
        if result.returncode != 0 or receipt.get("status") != "passed":
            raise ValueError("original prepared packet replay failed: " + receipt.get("error", "see checks/receipt.json"))
        if receipt.get("participant_sessions") != 0 or receipt.get("participant_deliveries") != 0 or receipt.get("launch_status") != "blocked":
            raise ValueError("prepared replay changed participant/launch state")
        report["status"] = "passed"
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        report["error"] = str(error)
    save(output / "prepared-replay.json", report)
    print(json.dumps({key: report[key] for key in ("status", "participant_sessions", "participant_deliveries")}))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

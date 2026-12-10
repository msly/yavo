#!/usr/bin/env python3
"""Re-read execution104 commands, bytes, products and complete archive inventory."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import execution_retirement as gate
from test_summary_receipt import verify_package

support, require = gate.support, gate.require


class Replay:
    live = False

    def __init__(self, work, report):
        self.work, self.report = work, report
        self.base = report["environment_overrides"]
        self.rows = {r["id"]: r for r in report["commands"]}
        require(len(self.rows) == len(report["commands"]), "duplicate replay command")
        self.labels, self.products, self.stabilities = [], set(), set()

    def file(self, name, payload):
        path = self.work / name
        require(path.read_bytes() == payload, "snapshot bytes differ: " + name)
        self.artifact(name, path)
        return path

    def artifact(self, name, path):
        require(name not in self.products, "duplicate replay artifact")
        self.products.add(name)
        require(path.is_file() and not path.is_symlink()
                and self.report["artifacts"][name] == support.identity(path), "artifact differs: " + name)
        return self.report["artifacts"][name]

    def command(self, label, argv, wanted, timeout=30, cwd=None, overrides=None, stdin=None,
                stdout_redirect=None, existing=None):
        require(label not in self.labels and existing is None, "duplicate replay step")
        self.labels.append(label)
        cwd = cwd or self.work
        logs = self.work / "commands" / label
        row = self.rows[label]
        record = row["command"]
        displayed = [v.decode("utf-8", "backslashreplace") if isinstance(v, bytes) else str(v) for v in argv]
        require(row["passed"] is True and row["expected"] == wanted
                and record == json.loads((logs / "command.json").read_bytes()), "raw command differs: " + label)
        require(record["argv"] == displayed and record["cwd"] == str(cwd)
                and record["environment"] == dict(self.base, **(overrides or {}))
                and record["timeout_seconds"] == timeout, "invocation differs: " + label)
        if any(isinstance(v, bytes) for v in argv):
            require(record["argv_bytes"] == [os.fsencode(v).hex() for v in argv], "native argv lost bytes")
        else:
            require("argv_bytes" not in record, "unexpected raw argument interpretation")
        for stream in ("stdout", "stderr"):
            path = logs / (stream + ".bin")
            require(path.is_file() and not path.is_symlink() and record[stream] == support.identity(path), "captured stream differs")
        if stdin is None:
            require(record["stdin"] == {"kind": "devnull"}, "unexpected stdin")
        else:
            path = logs / "stdin.bin"
            require(path.read_bytes() == stdin and record["stdin"] == support.identity(path), "file stdin differs")
        if stdout_redirect is None:
            require("output_redirections" not in record, "unexpected redirected stream")
        else:
            support.validate_output_redirections(record, {"stdout": "file"})
            require(record["output_redirections"]["stdout"]["path"] == str(stdout_redirect), "output destination differs")
        out, err = (logs / "stdout.bin").read_bytes(), (logs / "stderr.bin").read_bytes()
        gate.judge(record, out, err, wanted)
        return record, out, err

    def stable(self, label, paths):
        self.stabilities.add(label)
        item = self.report["stability"][label]
        require(item["before"] == item["after"] == [support.identity(p) for p in paths]
                and item["observed_seconds"] >= 0.1, "returned descendant output was not stable")

    def complete(self):
        require(self.labels == [r["id"] for r in self.report["commands"]]
                and self.products == set(self.report["artifacts"])
                and self.stabilities == set(self.report["stability"]), "receipt inventory is incomplete or reordered")


def verify(output, bootstrap_output, archive):
    bound = {}
    freeze, original = gate.frozen_inputs(bound)
    stages, zig, version, archive_hash, upstream, before = gate.qualified(bootstrap_output, bound)
    raw = (output / "receipt.json").read_bytes()
    report = json.loads(raw)
    work = Path(report["work"])
    require(work == work.resolve() and work.parent == output and work.name.startswith("attempt-")
            and (work / "receipt.json").read_bytes() == raw, "attempt receipt identity")
    require(report["schema"] == gate.SCHEMA and report["status"] == "passed"
            and report["formal"] is True and report["reference_mode"] == "frozen-fixtures"
            and report["bootstrap"] == upstream
            and report["source_free_before"] == report["source_free_after"] == before
            and report["frozen_input_sha256"] == gate.FREEZE_SHA256
            and report["platform"] == sys.platform and report["environment_removed"] == list(gate.REMOVE_ENV)
            and report["environment_overrides"] == gate.environment(work, zig), "formal qualification differs")
    require(report["producers"] == {r: support.identity(p) for r, p in stages.items()}
            and report["toolchain"] == {"zig": support.identity(zig), "version": version, "locked_archive": archive_hash}
            and report["python"] == support.identity(Path(sys.executable).resolve()), "producer/toolchain identity")
    require(report["complete_inventory"] is True and report["inputs_unchanged"] is True
            and report["execution_count"] == len(report["commands"])
            and all(support.digest(Path(p)) == sha for p, sha in report["bound_inputs"].items())
            and all(report["bound_inputs"].get(p) == sha for p, sha in bound.items()), "bound inputs differ")
    replay = Replay(work, report)
    hashes = gate.exercise(replay, stages, zig, Path(sys.executable).resolve(), version, freeze, original)
    replay.complete()
    require(report["generated_c_by_source"] == hashes, "frontend C equality evidence differs")
    package = verify_package(output, archive, prefix="execution-retirement")
    return {"schema": "yavo-execution-retirement-verification/1", "status": "passed",
            "formal": report["formal"], "reference_mode": report["reference_mode"],
            "bootstrap_receipt_sha256": upstream["receipt_sha256"], "execution_count": len(report["commands"]),
            "frozen_input_sha256": gate.FREEZE_SHA256, "receipt_sha256": support.sha(raw),
            "original_yavo_sources": len(hashes), "package": package}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=gate.DEFAULT)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    archive = (args.archive or output.with_suffix(".tar.gz")).resolve()
    witness = archive.with_suffix(archive.suffix + ".verification.json")
    witness.unlink(missing_ok=True)
    try:
        result = verify(output, args.bootstrap_output, archive)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        result = {"status": "failed", "error": str(error)}
    support.save(witness, result)
    print(json.dumps(result, ensure_ascii=False))
    return int(result["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())

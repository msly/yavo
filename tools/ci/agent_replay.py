#!/usr/bin/env python3
"""Replay the frozen round-five Yavo first drafts through one compiler (phase C regression).

The 24 deliveries (two independent sessions x T01-T12) were written by cold-start
agents against the round-five rules. This script rebuilds each *first* snapshot with
the compiler under test and judges it with the frozen public and hidden cases, so a
batch can be compared with earlier ones without new agent sessions. It measures
language coverage on real agent programs: first-build success, public/hidden
correctness of what builds, and the first diagnostic of what does not. It does not
measure repair rounds, which need live participants.

    python3 tools/ci/agent_replay.py --compiler build/seed/yavo [--json out.json]
"""
import argparse
import base64
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments/coldstart-2026-11-22-r5"
RUNS = ("yavo-a", "yavo-b")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def text(stream):
    if isinstance(stream, dict):
        if "base64" in stream:
            return base64.b64decode(stream["base64"]).decode("utf-8", "replace")
        return stream.get("text") or ""
    return stream or ""


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--json", type=Path, help="write the summary here")
    parser.add_argument("--keep", type=Path, help="keep the judge's full reports in this directory")
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    header = ROOT / "compiler/runtime/yavo_rt.h"
    config = {"yavo": {"argv": [str(compiler), "build", "{entry}", "-o", "{output}"],
                       "env": {"YAVO_ALLOC_CHECK": "1"},
                       "identity_files": {str(compiler): sha256(compiler), str(header): sha256(header)}}}
    work = args.keep or Path(tempfile.mkdtemp(prefix="agent-replay-"))
    work.mkdir(parents=True, exist_ok=True)
    config_path = work / "compiler-config.json"
    config_path.write_text(json.dumps(config, indent=1))
    rows = []
    for run in RUNS:
        out = work / run
        done = subprocess.run(["perl", str(EXP / "judge/evaluate.pl"),
                               "--cases", str(EXP / "judge/cases.json"),
                               "--submission", str(EXP / "runs" / run / "submission.json"),
                               "--compiler-config", str(config_path),
                               "--output", str(out)], capture_output=True, text=True)
        report = out / "report.json"
        if done.returncode != 0 or not report.exists():
            sys.exit("judge failed for %s: %s" % (run, (done.stderr or done.stdout)[-400:]))
        for task in json.loads(report.read_text())["tasks"]:
            first = task["first"]
            row = {"run": run, "task": task["id"], "built": bool(first["build_passed"]),
                   "public": [first["public"]["passed"], first["public"]["total"]],
                   "hidden": [first["hidden"]["passed"], first["hidden"]["total"]],
                   "diagnostic": ""}
            if not row["built"]:
                lines = (text(first["build"]["stderr"]) or text(first["build"]["stdout"])).strip().splitlines()
                row["diagnostic"] = lines[0].replace(str(ROOT) + "/", "")[:200] if lines else ""
            row["correct"] = row["built"] and first["public"]["all_passed"] and first["hidden"]["all_passed"]
            rows.append(row)
    summary = {"compiler": str(compiler), "compiler_sha256": sha256(compiler),
               "deliveries": len(rows),
               "first_build": sum(r["built"] for r in rows),
               "fully_correct": sum(bool(r["correct"]) for r in rows),
               "public": [sum(r["public"][0] for r in rows), sum(r["public"][1] for r in rows)],
               "hidden": [sum(r["hidden"][0] for r in rows), sum(r["hidden"][1] for r in rows)],
               "rows": rows}
    for r in rows:
        print("%-7s %s %-7s public %d/%d hidden %d/%d %s" % (
            r["run"], r["task"], "ok" if r["correct"] else ("built" if r["built"] else "REJECT"),
            r["public"][0], r["public"][1], r["hidden"][0], r["hidden"][1], r["diagnostic"]))
    print("first build %d/%d, fully correct %d/%d, public %d/%d, hidden %d/%d" % (
        summary["first_build"], summary["deliveries"], summary["fully_correct"], summary["deliveries"],
        *summary["public"], *summary["hidden"]))
    if args.json:
        args.json.write_text(json.dumps(summary, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

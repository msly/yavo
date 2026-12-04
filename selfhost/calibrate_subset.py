#!/usr/bin/env python3
"""Calibrate planning flags using accepted run/panic fixtures, without C builds."""
from __future__ import annotations
import argparse
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("subset_sweep", ROOT/"selfhost/subset_sweep.py")
sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sweep)

# Batches delivered after the Rust analyzer was frozen (HANDOFF section 36, decision 31). The analyzer
# no longer learns new selfhost capability, so for these only the selfhost compiler's own acceptance
# is required; the analyzer's raw blockers are still recorded but cannot fail the calibration.
POST_FREEZE_BATCHES = frozenset({"integers60", "methods61", "floats62", "closures63", "mapset64", "slices65", "stdlib66", "intkeys67", "mutiter68", "drop69", "protocol70", "box71", "interface72", "collections73", "genericmethods74", "mapviews75", "arenaid76", "shared77", "threads78", "channels79", "dyncaps80"})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analyzer",type=Path,required=True)
    parser.add_argument("--selfhost",type=Path,required=True)
    parser.add_argument("--json",type=Path,required=True)
    parser.add_argument("--profile",choices=("batch51","batch52","batch53","batch55","batch56","batch57","batch58"),default="batch58")
    args=parser.parse_args()
    analyzer,selfhost=args.analyzer.resolve(),args.selfhost.resolve()
    manifest=json.loads((ROOT/"selfhost/tests/cases.json").read_bytes())
    rows=[]
    for case in manifest["cases"]:
        if case["kind"] not in ("run","panic"):continue
        row={"id":case["id"],"file":case["file"],"kind":case["kind"]}
        if case.get("source_prefix"):
            row.update({"status":"skipped","reason":"requires source_prefix composition",
                        "prefix":case["source_prefix"]})
        else:
            path=ROOT/"selfhost/tests"/case["file"]
            actual=sweep.check(selfhost,path)
            model=sweep.analyze(analyzer,path,30,args.profile)
            row.update({"selfhost":actual,"raw_model_blockers":model.get("blockers",{}),
                        "unknown":model.get("unknown",[]),
                        "ast_complete":model.get("ast_complete",False)})
            if case.get("batch") in POST_FREEZE_BATCHES:
                row["analyzer_required"]=False
                row["status"]="passed" if actual["exit"]==0 else "failed"
            else:
                row["status"]="passed" if (actual["exit"]==0 and row["ast_complete"] and not row["raw_model_blockers"]) else "failed"
        rows.append(row)
    report={"schema":"yavo-subset-profile-calibration/1",
            "scope":"Read-only check and raw AST/HIR flags for current run/panic fixtures; source_prefix cases explicitly skipped; fixtures of post-freeze batches require only selfhost acceptance; no program execution or C compilation.",
            "analyzer_sha256":sweep.sha256(analyzer),"selfhost_sha256":sweep.sha256(selfhost),
            "summary":{k:sum(r["status"]==k for r in rows) for k in ("passed","failed","skipped")},
            "rows":rows}
    report["passed"]=report["summary"]["failed"]==0
    args.json.parent.mkdir(parents=True,exist_ok=True)
    args.json.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report["summary"]))
    for row in rows:
        if row["status"]=="failed":
            print(row["file"],row["selfhost"]["exit"],list(row["raw_model_blockers"]),row["unknown"])
    return 0 if report["passed"] else 1


if __name__=="__main__":sys.exit(main())

#!/usr/bin/env python3
"""D30 strict dual-compiler gate. Only the current entry and one C file are staged."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import subprocess as sp
import tempfile


BASE = "6b649c034737bd03498b83425174608931efc1c6"
TREE = BASE + ":selfhost/tests"
REGISTRY_SHA = "43eb3d68d858d253c5cc8dfa68f2c5157f4537f8787e785c8020d88805eb0992"
# Ordered source digests from D28's frozen run (including source_prefix).
SOURCES_SHA = "1487e3b1d675388b1dd4fbf8589962abddf048b1b02e625ec86a92797c816bc5"
D28 = runpy.run_path(str(Path(__file__).resolve().parents[1] / "yv-d28-inference/corpus.py"))
digest, record, budget = (D28[k] for k in ("digest", "record", "budget"))
EMPTY = digest(b"")


def git(*args):
    return sp.check_output([*D28["GIT"], *args])


def classify(row):
    """Changes are classified for review, NEVER silently accepted."""
    want = 0 if row["kind"] in ("run", "panic") else 1
    pairs = [row["check"], row["text"]]
    row["registry_status_match"] = all(result[0] == want for pair in pairs for result in pair)
    if any(result[0] not in (0, 1) for pair in pairs for result in pair):
        return "unexpected-exit"
    if any(j[0] != t[0] for j, t in zip(*pairs)):
        return "plain-json-disagreement"
    old, new = (x[0] for x in row["check"])
    if old != want:
        return "baseline-registry-mismatch"
    if old == 0 and new != 0:
        return "accepted-now-rejected"
    if old == 1 and new == 0:
        prior = json.loads(row["detail"]["check"][0][1])["diagnostics"]
        if (len(prior) == 1 and prior[0]["code"] == "E0001"
                and prior[0]["message"].startswith("cannot infer every type argument")):
            return "review-new-inference"
        return "unexpected-acceptance"
    if not row["exact"]:
        return "diagnostic-drift"
    if any(j[1] == EMPTY or j[2] != EMPTY or t[1] != EMPTY or (t[2] == EMPTY) != (want == 0)
           for j, t in zip(*pairs)):
        return "incorrect-check-streams"
    if want == 0:
        if any(x[:3] != [0, EMPTY, EMPTY] or x[3] == EMPTY for x in row["emit"]):
            return "emit-failed"
        if not row["emit_exact"]:
            return "generated-c-drift"
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path, nargs="?", help="D28 compiler, unchanged at D29 integration")
    p.add_argument("new", type=Path, nargs="?", help="D30 compiler")
    p.add_argument("--scratch", type=Path, required=True)
    p.add_argument("--plan", action="store_true", help="preflight frozen inputs, no compilation or staging")
    args = p.parse_args()
    if not args.plan and not (args.old and args.new):
        p.error("supply both compilers unless using --plan")
    scratch = args.scratch.resolve(strict=True)
    # Reuse D28's byte-for-byte runner and batched Git reader, but only for
    # the identical frozen tree. No edits, checkout or regeneration of tests.
    tree_id = git("rev-parse", TREE).strip()
    registry = git("show", TREE + "/cases.json")
    if tree_id != git("rev-parse", D28["TREE"]).strip() or digest(registry) != REGISTRY_SHA:
        raise ValueError("frozen D28/D29 corpus mismatch")
    cases = json.loads(registry)["cases"]
    entries = {Path(c["file"]) for c in cases}
    groups = {q.parts[0] for q in entries}
    tree = git("ls-tree", "-r", "--name-only", TREE).decode().splitlines()
    sources = {Path(s) for s in tree if s.endswith(".yv") and s.split("/")[0] in groups}
    dirs = {par for src in sources for par in src.parents}
    helpers = sources - entries
    peak = len(dirs) + len(helpers) + 2
    if len(entries) != 2241 or len(cases) != 2241 or not entries <= sources or peak > 100:
        raise ValueError("invalid fixture set or scratch budget")
    budget(scratch, peak)
    header = dict(base=BASE, cases=len(cases), tree=tree_id.decode(), registry_sha256=digest(registry),
                  scratch_inodes=peak, kinds=Counter(c["kind"] for c in cases))
    if args.plan:
        record(**header, plan_only=True)
        return 0
    compilers = [q.resolve(strict=True) for q in (args.old, args.new)]
    hashes = [digest(q.read_bytes()) for q in compilers]
    if hashes[0] == hashes[1]:
        raise ValueError("not a differential: identical compiler binaries")
    record(**header, compiler_sha256=hashes)
    stats, differences, inputs = Counter(), Counter(), sha256()
    with tempfile.TemporaryDirectory(dir=scratch, prefix="d30-corpus-") as dest, \
            sp.Popen([*D28["GIT"], "cat-file", "--batch"], stdin=sp.PIPE, stdout=sp.PIPE) as batch:
        work = Path(dest)
        os.environ["TMPDIR"] = str(work)
        for d in sorted(dirs):
            (work / d).mkdir(exist_ok=True, parents=True)
        for helper in sorted(helpers):
            (work / helper).write_bytes(D28["blob"](batch, helper))
        for case in cases:
            budget(work)
            name = case["file"]
            source = D28["blob"](batch, name)
            if "source_prefix" in case:
                prefix = Path(case["source_prefix"]).relative_to("tests")
                source = D28["blob"](batch, prefix) + source
                name = "input.yv"
            with (work / name).open("xb") as f:
                f.write(source)
            row = D28["compare"](work, compilers, case, name, digest(source))
            (work / name).unlink()
            inputs.update(row["source_sha256"].encode())
            reason = classify(row)
            if reason:
                row["difference"] = reason
                differences[reason] += 1
            stats["checked"] += 1
            stats["unexpected"] += int(bool(reason))
            for key in ("exact", "registry_status_match"):
                stats[key] += row[key]
            if "emit_exact" in row:
                stats["emit_checked"] += 1
                stats["emit_exact"] += row["emit_exact"]
                stats["emitted_success"] += all(x[0] == 0 and x[3] != EMPTY for x in row["emit"])
            record(**row)
    ok = (not differences and batch.returncode == 0 and inputs.hexdigest() == SOURCES_SHA
          and stats["checked"] == stats["exact"] == stats["registry_status_match"] == 2241
          and stats["emit_checked"] == stats["emit_exact"] == stats["emitted_success"] == 960)
    record(summary=stats, passed=ok, differences=differences, exclusions=0, inputs_sha256=inputs.hexdigest())
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())

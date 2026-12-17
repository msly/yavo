"""Old-source front-end differential, not a Full build or an execution test.

From this repo, with a full D20 object database (a sparse worktree is fine):
python3 -B experiments/yv-d21-fields/corpus.py --old "$D20" --new "$D21" \
    --scratch "$EVIDENCE" > "$EVIDENCE/corpus.jsonl"
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile

BASE = "f1190a045acc0f8d0ff8d1f37c52cd433d5cc9ec"
TREE = BASE + ":selfhost/tests"
ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return sha256(data).hexdigest()


def record(**row):
    print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)


def budget(path, extra=0):
    fs = os.statvfs(path)
    if fs.f_bavail * fs.f_frsize < 3_000_000_000 + (32 << 20) or fs.f_favail < 150_010 + extra:
        raise RuntimeError("insufficient free bytes or inodes for low-space corpus")


def blob(git, path):
    git.stdin.write(f"{TREE}/{path}\n".encode())
    git.stdin.flush()
    _, kind, size = git.stdout.readline().split()
    if kind != b"blob":
        raise ValueError(path)
    data = git.stdout.read(int(size))
    if len(data) != int(size) or git.stdout.read(1) != b"\n":
        raise IOError(path)
    return data


def accepted(case):
    return case["kind"] in ("run", "panic")


def expected(case, result, source_hash):
    status, out, err = result
    if status != int(not accepted(case)) or err:
        return False
    try:
        doc = json.loads(out)
        errors = [d for d in doc["diagnostics"] if d["severity"] == "ERROR"]
        if doc["source_sha256"] != source_hash or doc["error_count"] != status or len(errors) != status:
            return False
        if accepted(case):
            return True
        first = errors[0]
        return (first["code"] == case["diagnostic"]
                and case.get("message", "") in first["message"]
                and ("diagnostic_at" not in case or
                     case["diagnostic_at"] == [first["line"], first["column"]]))
    except (ValueError, KeyError, TypeError):
        return False


def compare(work, compilers, case, name, source_hash):
    def run(exe, *args):
        p = sp.run([exe, *args], cwd=work, capture_output=True, timeout=30)
        return p.returncode, p.stdout, p.stderr

    checks = [run(exe, "check", name, "--json") for exe in compilers]
    good = all(expected(case, check, source_hash) for check in checks)
    row = dict(id=case["id"], file=case["file"], kind=case["kind"], source_sha256=source_hash,
               check_equal=checks[0] == checks[1], oracle_ok=good,
               check_sha256=[digest(c[1]) for c in checks])
    if not good or not row["check_equal"]:
        row["checks"] = [[rc, out.decode(errors="replace"), err.decode(errors="replace")]
                         for rc, out, err in checks]
    if accepted(case):
        emitted = []
        target = work / "out.c"
        for exe in compilers:
            result = run(exe, "emit-c", name, "-o", target.name)
            data = target.read_bytes() if target.exists() else b""
            target.unlink(missing_ok=True)
            emitted.append((result, data))
        row["c_sha256"] = [digest(data) for _, data in emitted]
        row["emit_ok"] = all(rc == 0 and data for (rc, _, _), data in emitted)
        row["emit_equal"] = emitted[0] == emitted[1]
        if not row["emit_ok"] or not row["emit_equal"]:
            row["emits"] = [[rc, out.decode(errors="replace"), err.decode(errors="replace")]
                            for (rc, out, err), _ in emitted]
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", action="store_true")
    for flag in ("--old", "--new", "--scratch"):
        parser.add_argument(flag, type=Path)
    args = parser.parse_args()
    git = ["git", "-C", ROOT]
    registry = sp.check_output([*git, "show", TREE + "/cases.json"])
    cases = json.loads(registry)["cases"]
    entries = {Path(c["file"]) for c in cases}
    groups = {p.parts[0] for p in entries}
    # Imports are rooted in the entry directory, including transitive ones.
    # No D20 registry entry imports another entry. Keep all sibling/nested
    # helper sources under the relevant top-level roots, without guessing
    # import syntax or inventing a file for intentional missing imports.
    tree = sp.check_output([*git, "ls-tree", "-r", "--name-only", TREE]).decode().splitlines()
    sources = {Path(f) for f in tree if f.endswith(".yv") and f.split("/")[0] in groups}
    helpers = sources - entries
    dirs = {parent for f in sources for parent in f.parents}
    peak = len(dirs) + len(helpers) + 2  # root included, one entry and one output
    if len(entries) != len(cases) or not entries <= sources or peak > 180:
        raise ValueError("unexpected registry, source tree, or inode budget")
    record(base=BASE, registry_sha256=digest(registry), cases=len(cases),
           kinds=Counter(c["kind"] for c in cases), helper_files=len(helpers),
           prefixes=sum("source_prefix" in c for c in cases), scratch_inodes=peak)
    if args.plan:
        return 0
    if not all([args.old, args.new, args.scratch]):
        parser.error("--old, --new and --scratch are required")
    compilers = [p.resolve(strict=True) for p in (args.old, args.new)]
    record(old_sha256=digest(compilers[0].read_bytes()), new_sha256=digest(compilers[1].read_bytes()))
    budget(args.scratch, peak)
    stats = Counter()
    with tempfile.TemporaryDirectory(dir=args.scratch, prefix="corpus-") as scratch, \
            sp.Popen([*git, "cat-file", "--batch"], stdin=sp.PIPE, stdout=sp.PIPE) as batch:
        work = Path(scratch).resolve()
        os.environ["TMPDIR"] = str(work)
        for d in sorted(dirs):
            (work / d).mkdir(exist_ok=True)
        for helper in sorted(helpers):
            (work / helper).write_bytes(blob(batch, helper))
        for case in cases:
            budget(work)
            name = case["file"]
            source = blob(batch, name)
            if "source_prefix" in case:
                source = blob(batch, Path(case["source_prefix"]).relative_to("tests")) + source
                name = "input.yv"
            (work / name).write_bytes(source)
            row = compare(work, compilers, case, name, digest(source))
            (work / name).unlink()
            stats["checked"] += 1
            stats["check_equal"] += row["check_equal"]
            stats["oracle_ok"] += row["oracle_ok"]
            if accepted(case):
                stats["emitted"] += 1
                stats["emit_ok"] += row["emit_ok"]
                stats["emit_equal"] += row["emit_equal"]
            record(**row)
    ok = (len(cases) == stats["checked"] == stats["check_equal"] == stats["oracle_ok"] and
          sum(map(accepted, cases)) == stats["emitted"] == stats["emit_ok"] == stats["emit_equal"])
    record(summary=stats, passed=ok, exclusions=0)
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())

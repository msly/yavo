#!/usr/bin/env python3
"""Frozen D29 caller compatibility, no caller edits or explicit outer [int]."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
ARCHIVE = "74a3e84d99d0c8f6bfdb5c9c87b5ce8e3ccd3c99bddca158111f159417e2ac94"
MANIFEST = "26953c8a88d38c0925590c8e8cf6fa6c4876bb7e5a1952337d763a8e19051f14"
MAKER = "6be179a835e0bb225b33f87baaf59aaed33d55a0509b9fbc3cad64d1542df781"
GENERIC = "90cce1734d9644078d8528d8f971613aaf7bd339ee3cc9cc0b0ea594e083002b"
SHAPES = {
    "slice": ["seq[0..3]", "(seq[0..3])", "wrapper seq[0..seq.len()]"],
    "qualified-view": ["maker.from(seq)", "maker.via[int](seq)", "maker.via(seq)"],
    "local-generic-view": ["reflect[int](seq)", "reflect(seq)", "wrapper reflect[T](seq)"],
    "discarded-temporary": ["drop maker.make()", "drop produce[int]()"],
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, context):
    if not condition:
        raise ValueError(context)


def budget(path):
    v = os.statvfs(path)
    require(v.f_favail > 150128 and v.f_bavail * v.f_frsize > 3_200_000_000,
            "insufficient headroom for probe scratch directory")


def frozen(archive):
    raw = (HERE / "cases.jsonl").read_bytes()
    require(sha(raw) == MANIFEST and sha((HERE / "maker.yv").read_bytes()) == MAKER, "fixture SHA")
    cases = [json.loads(line) for line in raw.splitlines()]
    require(len(set(c["name"] for c in cases)) == len(cases) == 44, "fixture count")
    regressions = {c["name"] for c in cases if c["old"] == "OK" and c["d29"] != "OK"}
    require(regressions == set(sum(SHAPES.values(), [])), "changed regression matrix")
    for c in cases:
        require(sha(c["source"].encode()) == c["sha256"], c["name"])
    if archive:
        data = archive.read_bytes()
        require(sha(data) == ARCHIVE, "D29 archive SHA")
        evidence = json.loads(data)["cases"]
        require(list(evidence) == [c["name"] for c in cases], "D29 case order")
        for c in cases:
            row = evidence[c["name"]]
            old, new = row["embedded"], row["generic"]
            require(old["source"] == new["source"] == c["source"] and
                    (old["code"], new["code"], row["explicit"]["code"], old.get("c_sha256")) ==
                    (c["old"], c["d29"], c["explicit"], c["c"]), c["name"])
    return cases


def overlay():
    # Only the a0366d3 signature. Pin the whole module, not just its header.
    src = (REPO / "std/iter.yv").read_bytes().replace(
        b"pub fn nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int of items",
        b"pub fn nextAdjacent[T](items: []T, pos: inout Cursor) -> ?[]T of items")
    require(sha(src) == GENERIC, "std/iter no longer matches D29 candidate")
    return src


def evaluate(wd, compiler, source, driver, local):
    if local:
        source = source.replace("use std/iter\n", "use iter\n", 1)
    data = source.encode()
    (wd / "probe.yv").write_bytes(data)
    c, exe = wd / "out.c", wd / "out"
    c.unlink(missing_ok=True)
    exe.unlink(missing_ok=True)

    def run(*cmd):
        return subprocess.run(cmd, capture_output=True, cwd=wd, timeout=60,
                              env={**os.environ, "TMPDIR": str(wd)})

    text = run(compiler, "check", "probe.yv")
    machine = run(compiler, "check", "probe.yv", "--json")
    emit = run(compiler, "emit-c", "probe.yv", "-o", "out.c")
    phases = {"check": text, "emit-c": emit}
    if driver:
        phases["build"] = run(compiler, "build", "probe.yv", "-o", "out", "--release")
    js = json.loads(machine.stdout)
    require(js["source_sha256"] == sha(data) and not machine.stderr, machine)
    if local:
        require(any(s["sha256"] == GENERIC for s in js["sources"]), "overlay not loaded")
    diagnostics = js["diagnostics"]
    rc = int(bool(diagnostics))
    require(js["error_count"] == len(diagnostics) == rc == machine.returncode, machine)
    for proc in phases.values():
        require(proc.returncode == rc and not proc.stdout and proc.stderr == text.stderr, proc)
    require(c.exists() == (not rc) and exe.exists() == (driver and not rc), "stale output")
    out = dict(source=sha(data), json=sha(machine.stdout), diagnostic=diagnostics,
               text=text.stderr.decode(), rc=rc, code=diagnostics[0]["code"] if rc else "OK")
    if rc:
        d = diagnostics[0]
        require(f':{d["line"]}:{d["column"]}: {d["code"]}: {d["message"]}' in out["text"], out)
        return out
    require(not text.stderr, text)
    out["c"] = sha(c.read_bytes())
    if not driver:
        cc = run("gcc", "-std=c17", "-D_GNU_SOURCE", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK",
                 "-O0", "-I" + str(REPO / "compiler/runtime"), "out.c", "-o", "out", "-lm", "-pthread")
        require(cc.returncode == 0, cc)
    prog = run(exe)
    require(prog.returncode == 0 and not prog.stderr, prog)
    out["stdout"] = prog.stdout.decode()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("old", type=Path, help="unmodified 6b649c0 compiler with int std/iter")
    ap.add_argument("new", type=Path)
    ap.add_argument("--scratch", required=True, type=Path)
    ap.add_argument("--mode", choices=["control", "overlay", "embedded"], default="embedded")
    ap.add_argument("--archive", type=Path, help="verify exact D29 evidence/impl/embedded.json")
    ap.add_argument("--driver", action="store_true", help="use native yavo build --release, not gcc")
    args = ap.parse_args()
    old, new, scratch = (p.resolve(strict=True) for p in (args.old, args.new, args.scratch))
    cases = frozen(args.archive)
    control = args.mode == "control"
    local = args.mode == "overlay"
    budget(scratch)
    report = dict(old=sha(old.read_bytes()), new=sha(new.read_bytes()), mode=args.mode,
                  build="yavo build --release" if args.driver else "gcc -O0 -DYV_ALLOC_CHECK",
                  archive_sha256=ARCHIVE, archive_checked=bool(args.archive), cases={})
    failed = []
    legal = []
    with tempfile.TemporaryDirectory(dir=scratch) as dest:
        wd = Path(dest)
        shutil.copyfile(HERE / "maker.yv", wd / "maker.yv")
        if local:
            (wd / "iter.yv").write_bytes(overlay())
        for case in cases:
            budget(wd)
            name, src = case["name"], case["source"]
            before = evaluate(wd, old, src, args.driver, False)
            require(before["code"] == case["old"] and before.get("c") == case["c"],
                    (name, "baseline differs from frozen D29", before))
            after = evaluate(wd, new, src, args.driver, local)
            if case["old"] == "OK":
                want = "" if name.startswith("drop ") else "2\n"
                require(before["stdout"] == want, (name, "baseline output", before))
                ok = after.get("stdout") == want
                if ok:
                    legal.append(name)
            elif control:
                ok = before == after
            elif case["d29"] == "OK":
                ok = after.get("stdout") == "west\n"
            else:
                # Invalid borrowed temporaries must reach E0305 after inference;
                # unresolved names may be rejected by inference or lookup.
                allowed = {case["explicit"]}
                if case["explicit"] == "E0010":
                    allowed.add(case["d29"])
                ok = after["code"] in allowed
            if control:
                ok = ok and before == after
            if not ok:
                failed.append(name)
            report["cases"][name] = dict(old=before, d29=case["d29"], new=after, ok=ok)
    report.update(legal_pass=len(legal), passed=len(cases) - len(failed), failed=failed,
                  regressions=[c["name"] for c in cases if c["old"] == "OK" and c["name"] not in legal],
                  shapes={s: [n for n in names if n not in legal] for s, names in SHAPES.items()})
    print(json.dumps(report, indent=2))
    print(f'{args.mode}: {len(legal)}/25 original; {report["passed"]}/44 total; failed={failed}', file=sys.stderr)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

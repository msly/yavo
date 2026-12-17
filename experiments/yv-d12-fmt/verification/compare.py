"""Linux black-box D12 equivalence gate. No production compiler changes or source rewrites."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
D11 = ROOT / "experiments/yv-d11-fmt"
CORPUS = ROOT / "selfhost/tests/original-corpus.json"
MANIFEST = "a6fef66afce2c2e2d87c6a7df3cd5b98e5bb33f41516c4e945db88931d5669b0"


def need(condition, *detail):
    if not condition:
        raise AssertionError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def guard(path):
    need(shutil.disk_usage(path).free > 3_000_000_000 + 384 * 1024**2, "insufficient disk budget")


def command(argv, cwd, env=None, timeout=60):
    p = subprocess.run(argv, cwd=cwd, env=env, input=b"", capture_output=True, timeout=timeout)
    need(p.returncode >= 0, "aborted", argv[:4], p.returncode, p.stderr[:300])
    return p.returncode, p.stdout, p.stderr


def success(argv, cwd, env=None, timeout=180):
    rc, out, err = command(argv, cwd, env, timeout)
    need(rc == 0 and not err, "child failure", argv[:4], rc, err[:500])
    return out


def replay(candidate, observer, tmp):
    # Re-use the unedited D11 black-box gates AND compare to D11's committed
    # results including input/output hashes, diagnostics and generated C.
    results = {}
    for name in ("cli", "budgets", "verification", "std-runtime"):
        folder = D11 / name
        args = [sys.executable, "-B", folder / "check.py", candidate]
        if name in ("verification", "std-runtime"):
            args.append(observer)
        actual = json.loads(success(args, tmp))
        path = folder / ("final-linux-x64.json" if name in ("cli", "verification") else "linux-x64.json")
        expected = json.loads(path.read_bytes())
        # Compiler identities are recorded separately. No diagnostic/semantic differences allowed.
        if name in ("cli", "verification"):
            for k in ("binary_sha256", "fmt_sha256", "observer_sha256"):
                if k in expected:
                    need(actual.pop(k) == sha((observer if k == "observer_sha256" else candidate).read_bytes()), k)
                    expected.pop(k)
        need(actual == expected, "D11 golden mismatch", name)
        results[name] = {"golden_sha256": sha(path.read_bytes()), "matched": True}
        if name == "verification":
            results[name].update(accepted=actual["format"]["accepted"], rejected=actual["format"]["rejected"],
                                 changed=len(actual["format"]["changed"]), counts=actual["observed"],
                                 entrypoints=len(actual["semantic"]),
                                 runtime={k: v["before_after"] for k, v in actual["semantic"].items()
                                          if "before_after" in v})
        if name == "cli":
            results[name].update(passed=actual["passed"], skipped=actual["skipped"])
    return results


def probes(compilers, tmp):
    # Both compilers see the same argv, absolute cwd, invalid sibling, and
    # original bytes. First failure wins even after accumulating 32 changes.
    cli = runpy.run_path(str(D11 / "cli/check.py"))
    verify = runpy.run_path(str(D11 / "verification/check.py"))
    snapshot = cli["snapshot"]
    dirty = "雪 dirty.yv"
    failures = {"syntax-" + k: v for k, v in verify["BAD"].items()}
    failures.update({"cli-" + k: v[0].encode() for k, v in cli["BAD"].items()})
    failures.update({
        "clean-style-invalid": b"fn main() {\n    let x =\n}\n",
        "cr-offset": "//雪\nfn main() {\r}".encode(),
        "invalid-utf8": b"//" + b"A" * 65533 + b"\xf0\x80\x80\x80",
        "after-prefix": b"fn main(){\n" + b"let x=1+2\r\n" * 5000 + b"println(1 + )\n}\n",
        "token-limit": b"x " * 524400,
        "depth-limit": b"(" * 257 + b")" * 257,
        "atom-limit": b"//\n" * 393216 + b"\n",
        # An overflow followed by an invalid gap must keep the same first error.
        "two-limits": b"//\n" * 393216 + b"\n\r",
        "byte-limit": b" " * (16 * 1024**2 + 1),
        "output-limit": b"fn main(){\n" + b"if true {\n" * 36 + b"//\n" * 120000 + b"}\n" * 37,
        "directory": None, "missing": None, "link": None, "fifo": None,
    })
    # A changed suffix after NUL must not trigger byte-identity reuse.
    # A UTF-8 scalar crossing the 65536-byte read boundary must stay intact.
    canonical = b'//x\0keep\r\nfn main() {\n    println("x")\n}\n'
    split = b"//" + b"x" * 65533 + "雪\r\nfn main() {}\n".encode()
    controls = {"nul.yv": (b'//x\0keep\r\nfn main(){\nprintln("x")\n}\n', canonical),
                "idempotent.yv": (canonical, canonical), "split.yv": (split, split)}
    with tempfile.TemporaryDirectory(dir=tmp) as case:
        root = Path(case)
        for name, (source, _) in controls.items():
            (root / name).write_bytes(source)
        pre = snapshot(root)
        for exe in compilers:
            for name, (_, expected) in controls.items():
                need(command([exe, "fmt", name], root) == (0, expected, b""), name)
            need(command([exe, "fmt", "--check", *controls], root) == (3, b"nul.yv\n", b""), "NUL batch")
            need(snapshot(root) == pre, "modified NUL or split fixture")
    records = []
    for key, data in failures.items():
        with tempfile.TemporaryDirectory(dir=tmp) as case:
            root, name = Path(case), key + ".yv"
            env = dict(os.environ, TMPDIR=case, HOME=case, PATH="")
            (root / dirty).write_text(cli["DIRTY"], encoding="utf8")
            (root / "later.yv").write_bytes(b"fn invalid(")
            if data is not None:
                (root / name).write_bytes(data)
            elif key == "directory":
                (root / name).mkdir()
            elif key == "link":
                (root / name).symlink_to(dirty)
            elif key == "fifo":
                os.mkfifo(root / name)
            pre = snapshot(root)
            diag = None
            for flags in ([name], ["--check", *([dirty] * 32), name, "later.yv"]):
                for exe in compilers:
                    code, out, err = command([exe, "fmt", *flags], root, env, timeout=5 if key == "fifo" else 30)
                    need(code == 1 and not out and err.startswith(name.encode() + b":"),
                         key, code, out[:100], err[:160])
                    need(snapshot(root) == pre, "modified input", key)
                    if diag is None:
                        diag = err
                    need(diag == err, "different diagnostic", key, diag, err)
            records.append(dict(name=name, input_sha256=sha(data) if data is not None else None,
                                exit=1, stderr=diag.decode("utf8"), stdout_bytes=0, unchanged=True))
    return {"paired_errors": len(records) * 2, "prior_dirty_paths": 32, "failures": records,
            "paired_successes": len(controls) + 1, "controls": {k: sha(v[1]) for k, v in controls.items()}}


def corpus(compilers, tmp):
    need(sha(CORPUS.read_bytes()) == MANIFEST, "changed manifest")
    cases = json.loads(CORPUS.read_bytes())["files"]
    need(len(cases) == 622, "incomplete corpus")
    # Use the same relative path and output name for both sides; rejected
    # inputs must not leave a C file. Hash ordered records only after equality.
    env = dict(os.environ, PATH="", YAVO_NO_CACHE="1", TMPDIR=str(tmp))
    encoded = tmp / "emitted.c"
    result = {}
    for mode in ("plain", "json", "emit-c"):
        digest = hashlib.sha256()
        accepted = 0
        for row in cases:
            name = row["path"]
            need(sha((ROOT / name).read_bytes()) == row["sha256"], name)
            args = {"plain": ["check", name], "json": ["check", name, "--json"],
                    "emit-c": ["emit-c", name, "-o", encoded]}[mode]
            pair = []
            for exe in compilers:
                streams = command([exe, *args], ROOT, env)
                rc = streams[0]
                need(rc == (0 if row["stage0_accepted"] else 1), mode, name, rc, streams[2][:120])
                need(encoded.exists() == (mode == "emit-c" and rc == 0), "unexpected C output", name)
                c = b""
                if encoded.exists():
                    c = encoded.read_bytes()
                    need(c, "empty emission", name)
                    encoded.unlink()
                pair.append((*streams, c))
            need(pair[0] == pair[1], mode, name)
            rc, out, err, c = pair[0]
            accepted += rc == 0
            digest.update(json.dumps([name, rc, sha(out), sha(err), sha(c)]).encode() + b"\n")
        result[mode] = dict(matched=len(cases), accepted=accepted, ordered_sha256=digest.hexdigest())
    return result


def build(compilers, tmp):
    # Real, uncached Yavo build (not just emit-c) against the same pinned
    # Zig; require identical generated C, not linker build IDs or timestamps.
    guard(tmp)
    app = ROOT / "examples/ndjson-to-csv"
    env = dict(os.environ, TMPDIR=str(tmp), ZIG_LOCAL_CACHE_DIR=str(tmp / "local"),
               ZIG_GLOBAL_CACHE_DIR=str(tmp / "global"), YAVO_NO_CACHE="1")
    env.pop("YAVO_CC", None)
    env.pop("YAVO_CACHE_DIR", None)
    out = []
    for role, exe in zip(("baseline", "candidate"), compilers):
        dst = tmp / role
        dst.mkdir()
        generated = dst / "app.c"
        target = dst / "ndjson-to-csv"
        success([exe, "build", "examples/ndjson-to-csv/main.yv", "-o", target,
                 "--emit-c", generated, "--release"], ROOT, env)
        status = success([sys.executable, "-B", app / "check.py", target], tmp, env)
        need(b"62 cases passed" in status, "NDJSON suite incomplete", status)
        out.append(dict(role=role, sha256=sha(target.read_bytes()), generated_sha256=sha(generated.read_bytes()),
                        checks=status.decode().strip()))
    need((tmp / "baseline/app.c").read_bytes() == (tmp / "candidate/app.c").read_bytes(), "build C changed")
    bad = "examples/interface-copy/reject_missing_reader.yv"
    errors = [command([exe, "build", bad, "-o", tmp / "bad"], ROOT, env) for exe in compilers]
    need(errors[0] == errors[1] and errors[0][0] == 1 and b"E0001" in errors[0][2] and not (tmp / "bad").exists(),
         "build diagnostic changed", errors)
    return dict(programs=out, rejection=errors[0][2].decode())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("baseline", "candidate", "observer"):
        ap.add_argument(key, type=Path)
    ap.add_argument("--tmpdir", type=Path, required=True)
    args = ap.parse_args()
    compilers = [x.resolve(strict=True) for x in (args.baseline, args.candidate, args.observer)]
    identities = [sha(x.read_bytes()) for x in compilers]
    need(len(set(identities)) == 3, "supply three distinct compilers: D11, D12 and D10")
    report = dict(zip(("baseline", "candidate", "observer"), identities))
    guard(args.tmpdir)
    with tempfile.TemporaryDirectory(prefix="d12-replay-", dir=args.tmpdir.resolve()) as work:
        os.environ["TMPDIR"] = work
        tmp = Path(work)
        for name, test in (("probes", probes), ("corpus", corpus), ("build", build)):
            report[name] = test(compilers[:2], tmp)
        report["d11"] = replay(compilers[1], compilers[2], tmp)
    need(identities == [sha(x.read_bytes()) for x in compilers], "changed compiler")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

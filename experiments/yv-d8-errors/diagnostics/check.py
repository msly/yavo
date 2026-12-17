"""Compare D7 and D8 Result diagnostics. No backend compilation or network I/O."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from survey.audit import BASE, wrong_e_sources

NOTE = ("`try` propagates errors unchanged; use `catch` instead to handle the error "
        "or return `err(...)` with the enclosing function's error type.")
# Frozen independently of diagnostic text matching. result_error_type.yv has
# the same E0001 message as result_try_error_type.yv, but MUST NOT get a note.
TARGETS = {
    "result_try_error_type.yv": ("expected int, found String", 2, 36),
    "project_wrong_e.yv": ("expected int, found JsonStringError", 7, 17),
    "http_wrong_e.yv": ("expected HttpError, found tcp.Error", 55, 18),
    "nominal.yv": ("expected High, found Low", 4, 35),
    "main.yv": ("expected int, found String", 3, 38),  # nested.yv, UTF-8 + CRLF
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(compiler, *args, status):
    p = subprocess.run([compiler, *args], cwd=ROOT, capture_output=True,
                       timeout=30, stdin=subprocess.DEVNULL)
    if p.returncode != status:
        raise RuntimeError((compiler, args, p.returncode, p.stderr[:500]))
    return p.stdout, p.stderr


def cases(tmp):
    tests = Path("selfhost/tests")
    for kind, status, count in (("run", 0, 15), ("reject", 1, 21)):
        paths = sorted((tests / kind).glob("result_*.yv"))
        assert len(paths) >= count
        for path in paths:
            yield path, status
    yield tests / "reject/borrowed_index_owned_annotation.yv", 1
    sources = wrong_e_sources()
    sources.update({
        "not-result.yv": "fn main() { let x = try 1 }\n",
        "payload.yv": "fn leaf() -> int ! String { return 1 }\n"
                      "fn outer() -> bool ! String { return try leaf() }\nfn main() {}\n",
        "nominal.yv": "enum Low { Oops }\nenum High { Oops }\n"
                      "fn leaf() -> int ! Low { return err(.Oops) }\n"
                      "fn outer() -> int ! High { return try leaf() }\nfn main() {}\n",
        "main.yv": "use nested\nfn main() {}\n",
    })
    (tmp / "nested.yv").write_bytes(("// 父调用者\r\nfn leaf() -> int ! String { return 1 }\r\n"
                                    "pub fn outer() -> int ! int { return try leaf() }\r\n").encode())
    for name, text in sources.items():
        path = tmp / name
        path.write_bytes(text.encode())
        yield path, 1


def compare(old, new, path, status, tmp):
    def check(compiler, *flags):
        return run(compiler, "check", path, *flags, status=status)

    before, after = check(old), check(new)
    a, b = check(old, "--json"), check(new, "--json")
    assert b == check(new, "--json-diagnostics") and not a[1] and not b[1]
    expected = json.loads(a[0])
    assert expected["error_count"] == status
    record = {"case": path.name, "sha256": sha(path), "status": status}
    if path.name in TARGETS:
        d, = expected["diagnostics"]
        p = d["primary"]
        assert (d["message"], d["line"], d["column"]) == TARGETS[path.name]
        assert d["code"] == "E0001" and not d["fixes"] and not d["notes"]
        assert Path(p["file"]).read_bytes()[p["start"]:p["end"]] == b"try"
        d["notes"] = [NOTE]
        assert json.loads(b[0]) == expected
        assert before[0] == after[0] == b"" and len(before[1].splitlines()) == 1
        assert after[1].splitlines() == [before[1].splitlines()[0] + b"; note: " + NOTE.encode()]
        record.update(message=d["message"], primary={**p, "file": Path(p["file"]).name},
                      primary_sha256=sha(Path(p["file"])))
        if path.name in ("result_try_error_type.yv", "nominal.yv"):
            args = ("fix", path, "--dry-run", "--json")
            fix = run(new, *args, status=1)
            assert fix == run(old, *args, status=1)
            plan = json.loads(fix[0])
            assert not any(plan[k] for k in ("changed", "would_change", "automatic", "applied", "candidates"))
            assert record["sha256"] == sha(path)
            record["fix_unchanged"] = True
    else:
        assert before == after and a == b
    if status == 0:
        a_c, b_c = tmp / (path.stem + "-old.c"), tmp / (path.stem + "-new.c")
        for out, compiler in ((a_c, old), (b_c, new)):
            assert run(compiler, "emit-c", path, "-o", out, status=0) == (b"", b"")
        assert a_c.read_bytes() == b_c.read_bytes()
        record["c_sha256"] = sha(b_c)
    else:
        out = tmp / "untouched.c"
        out.write_bytes(b"keep\n")
        assert run(new, "emit-c", path, "-o", out, status=1) == after
        assert out.read_bytes() == b"keep\n"
    return record


def main():
    if not __debug__:
        raise RuntimeError("assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args()
    old, new = args.old.resolve(strict=True), args.new.resolve(strict=True)
    os.chdir(ROOT)  # Stable relative fixture paths: emit-c embeds the input spelling.
    with tempfile.TemporaryDirectory(prefix="yv-d8-diagnostics-") as folder:
        tmp = Path(folder)
        results = [compare(old, new, p, s, tmp) for p, s in cases(tmp)]
    assert {r["case"] for r in results if "primary" in r} == TARGETS.keys()
    print(json.dumps({"baseline": BASE, "old_sha256": sha(old), "new_sha256": sha(new),
                      "note": NOTE, "total": len(results), "noted": len(TARGETS),
                      "unchanged": len(results) - len(TARGETS), "results": results}, indent=2))


if __name__ == "__main__":
    main()

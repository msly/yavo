"""Portable, byte-exact std/path tests. All inputs are data, not host paths."""
import argparse
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
NAMES = ("baseName", "parent", "extension")

# path -> (baseName, parent, extension). Keep these explicit, independent
# of both the generated oracle below and the host's os.path convention.
CASES = {
    "": ("", "", ""),
    "x": ("x", "", ""),
    "/": ("", "/", ""),
    "////": ("", "/", ""),
    "//a": ("a", "/", ""),
    "///a//b///": ("b", "///a", ""),
    "a//b///c.yv/": ("c.yv", "a//b", "yv"),
    "a/./../.": (".", "a/./..", ""),
    "a/../b": ("b", "a/..", ""),
    "p/..": ("..", "p", ""),
    "dir.txt/name": ("name", "dir.txt", ""),
    "/a.tar.gz": ("a.tar.gz", "/", "gz"),
    ".env": (".env", "", ""),
    ".x.y": (".x.y", "", "y"),
    "..a": ("..a", "", "a"),
    "p/file.": ("file.", "p", ""),
    "p/file..txt": ("file..txt", "p", "txt"),
    " a /x y.z ": ("x y.z ", " a ", "z "),
    "雪/花.字": ("花.字", "雪", "字"),
    "🌳/e\u0301．txt": ("e\u0301．txt", "🌳", ""),  # full-width dot is data
    r"C:\work\a.txt": (r"C:\work\a.txt", "", "txt"),
    r"\\host\share/a\b": (r"a\b", r"\\host\share", ""),
    "a\0b.c": ("a\0b.c", "", "c"),
}


def cases():
    rows = CASES.copy()
    for n in range(6):
        for chars in itertools.product("/.x雪", repeat=n):
            s = "".join(chars)
            head, sep, base = s.rstrip("/").rpartition("/")
            parent = head.rstrip("/") or ("/" if sep or s.startswith("/") else "")
            stem, _, suffix = base.rpartition(".")
            rows.setdefault(s, (base, parent, suffix if stem else ""))
    long = "x" * 65537
    rows[long + "/雪"] = ("雪", long, "")
    rows["p/." + long] = ("." + long, "p", "")
    rows["/x.y" + "/" * 65537] = ("x.y", "/", "y")
    return rows


def run(*args, work, data=b"", rc=0):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    result = subprocess.run(args, cwd=work, input=data, capture_output=True, timeout=300, env=env)
    if result.returncode != rc or result.stderr:
        raise AssertionError((args, result.returncode, result.stderr[:2000], result.stdout[:1000]))
    return result.stdout.replace(b"\r\n", b"\n") if os.name == "nt" else result.stdout


def exercise(binary, work):
    rows = cases()
    data = "".join(s + "\n" for s in rows).encode()
    actual = run(binary, work=work, data=data).split(b"\n")
    if len(actual) != len(rows) * 3 + 1 or actual[-1] != b"":
        raise AssertionError((binary.name, "wrong output framing", len(actual)))
    for i, (s, expected) in enumerate(rows.items()):
        for j, value in enumerate(expected):
            got = actual[i * 3 + j]
            if got != value.encode():
                raise AssertionError((binary.name, i, s[:100], NAMES[j], got[:100], value[:100]))
    print(binary.name, len(rows), "paths x 3 views passed", flush=True)


def diagnostics(yavo, work):
    def reject(name, source, code, line=2):
        entry = work / (name + ".yv")
        entry.write_bytes((source + "\n").encode())
        report = json.loads(run(yavo, "check", entry, "--json", work=work, rc=1))
        actual = [(Path(d["file"]).name, d["code"], d["line"])
                  for d in report["diagnostics"] if d["severity"] == "ERROR"]
        if actual != [(entry.name, code, line)]:
            raise AssertionError((name, code, line, report))
        print(name, code, line)
        return entry

    reject("collision", "use std/path\nuse path\nfn main() {}", "E0011")
    reject("reverse", "use path\nuse std/path\nfn main() {}", "E0011", 1)
    reject("privateHelper", 'use std/path\nfn main() { println(path.trimSlashes("x", 1)) }', "E0010")
    reject("wrongType", "use std/path\nfn main() { println(path.parent(1)) }", "E0001")
    reject("escape", """use std/path
fn bad() -> str of static {
    let s = "a/b.txt".toString()
    return path.extension(s)
}
fn main() {}""", "E0303", 4)
    for name in NAMES:
        reject("borrow_" + name, """use std/path
fn main() {
    var s = "a/b.txt".toString()
    let view = path.""" + name + """(s)
    s.push("x")
    println(view)
}""", "E0102", 5)
    entry = reject("missingImport", 'fn main() { println(path.baseName("a/b")) }', "E0010", 1)
    before = entry.read_bytes()
    run(yavo, "fix", entry, "--json", work=work)
    if entry.read_bytes() != b"use std/path\n" + before:
        raise AssertionError("missing import not repaired exactly")
    run(yavo, "check", entry, work=work)
    print("missing import repair passed")


def check(yavo, gcc, work):
    # The standard import must not read either of these project files.
    (work / "std").mkdir()
    (work / "std/path.yv").write_bytes(b"must not be parsed\n")
    (work / "path.yv").write_bytes(b"pub fn baseName(n: int) -> int { return n }\n")
    local = work / "local.yv"
    local.write_bytes(b"use path\nfn main() { println(path.baseName(42)) }\n")
    run(yavo, "check", local, work=work)
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    for name in NAMES:
        info = json.loads(run(yavo, "allocations", "path." + name, "--file", entry, "--json", work=work))
        if info["status"] != "no_alloc" or info["has_unknown"]:
            raise AssertionError((name, info))
        print("path." + name, "no_alloc")
    diagnostics(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("path-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "probe.c", work / "path-asan-ubsan"
        run(yavo, "emit-c", entry, "-o", c, work=work)
        run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-DYV_ALLOC_CHECK",
            "-I", ROOT / "compiler/runtime", c, "-o", binary, work=work)
        symbols = run("nm", "-u", binary, work=work)
        for marker in (b"__asan_report_", b"__ubsan_handle_"):
            if marker not in symbols:
                raise AssertionError(("missing instrumentation", marker))
        print("generated C: ASan and UBSan instrumentation verified")
        exercise(binary, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux: run generated C with GCC ASan/UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-path-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

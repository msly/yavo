"""Portable, byte-exact std/strings tests."""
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
NAMES = ("stripPrefix", "stripSuffix")

# (text, affix) -> (prefix result, suffix result). None and "" are distinct.
CASES = {
    ("", ""): ("", ""),
    ("", "a"): (None, None),
    ("x", ""): ("x", "x"),
    ("雪", "雪"): ("", ""),
    ("abc", "abcd"): (None, None),
    ("ababa", "aba"): ("ba", "ab"),
    ("abcabc", "abc"): ("abc", "abc"),
    ("abc", "b"): (None, None),
    ("Aa", "a"): (None, "A"),
    (" a ", " "): ("a ", " a"),
    (" a ", "a"): (None, None),
    ("🌲树🌲", "🌲"): ("树🌲", "🌲树"),
    ("ê", "e\u0302"): (None, None),
    ("e\u0302", "\u0302"): (None, "e"),
    ("x\0t", "x\0"): ("t", None),
    ("x\0t", "\0t"): (None, "x"),
    ("x\0t", "x\0z"): (None, None),
    ("+\t-", "\t-"): (None, "+"),
}


def cases():
    rows = CASES.copy()
    # compare against Python's independent Unicode string semantics; the
    # wire format below compares the corresponding UTF-8 bytes exactly.
    words = ["".join(p) for n in range(4) for p in itertools.product("aA雪", repeat=n)]
    for text, affix in itertools.product(words, repeat=2):
        pre = text[len(affix):] if text.startswith(affix) else None
        post = text[:len(text) - len(affix)] if text.endswith(affix) else None
        rows.setdefault((text, affix), (pre, post))
    long = "x" * 65537
    rows[long + "🌲", long] = ("🌲", None)
    rows["🌲" + long, long] = (None, "🌲")
    rows[long + "a", long + "A"] = (None, None)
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
    data = "".join(text + "\n" + affix + "\n" for text, affix in rows).encode()
    actual = run(binary, work=work, data=data).split(b"\n")
    if len(actual) != len(rows) * 2 + 1 or actual[-1] != b"":
        raise AssertionError((binary.name, "wrong output framing", len(actual)))
    for i, ((text, affix), expected) in enumerate(rows.items()):
        for j, value in enumerate(expected):
            got = actual[i * 2 + j]
            want = b"-" if value is None else b"+" + value.encode()
            if got != want:
                raise AssertionError((binary.name, i, text[:60], affix[:60], NAMES[j],
                                      got[:100], want[:100]))
    print(binary.name, len(rows), "pairs x 2 optional views passed", flush=True)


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

    reject("collision", "use std/strings\nuse strings\nfn main() {}", "E0011")
    reject("reverse", "use strings\nuse std/strings\nfn main() {}", "E0011", 1)
    for name in NAMES:
        reject("type_" + name, 'use std/strings\nfn main() { let v = strings.' +
               name + '("abc", 1) }', "E0001")
        reject("escape_" + name, """use std/strings
fn bad() -> ?str of static {
    let s = "aba".toString()
    return strings.""" + name + """(s, "a")
}
fn main() {}""", "E0303", 4)
        reject("origin_" + name, """use std/strings
fn bad(text: str, affix: str) -> ?str of affix {
    return strings.""" + name + """(text, affix)
}
fn main() {}""", "E0303", 3)
        reject("borrow_" + name, """use std/strings
fn main() {
    var s = "aba".toString()
    let view = strings.""" + name + """(s, "a")
    s.push("x")
    println(view ?? "miss")
}""", "E0102", 5)
    entry = reject("missingImport", 'fn main() { println(strings.stripPrefix("abc", "a") ?? "miss") }',
                   "E0010", 1)
    before = entry.read_bytes()
    run(yavo, "fix", entry, "--json", work=work)
    if entry.read_bytes() != b"use std/strings\n" + before:
        raise AssertionError("missing import not repaired exactly")
    run(yavo, "check", entry, work=work)
    print("missing import repair passed")


def check(yavo, gcc, work):
    # The standard import must not read either of these project files.
    (work / "std").mkdir()
    (work / "std/strings.yv").write_bytes(b"must not be parsed\n")
    (work / "strings.yv").write_bytes(b"pub fn stripPrefix(n: int) -> int { return n }\n")
    local = work / "local.yv"
    local.write_bytes(b"use strings\nfn main() { println(strings.stripPrefix(42)) }\n")
    run(yavo, "check", local, work=work)
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    for name in NAMES:
        info = json.loads(run(yavo, "allocations", "strings." + name, "--file", entry, "--json", work=work))
        if info["status"] != "no_alloc" or info["has_unknown"]:
            raise AssertionError((name, info))
        print("strings." + name, "no_alloc")
    diagnostics(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("strings-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "probe.c", work / "strings-asan-ubsan"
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
    with tempfile.TemporaryDirectory(prefix="yv-strings-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

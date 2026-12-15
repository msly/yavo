"""Qualify std/math.gcd and the pre-existing floating-point builtins."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MIN = -(1 << 63)
MAX = (1 << 63) - 1


def cases():
    # Domain rejection is none, distinct even from a valid zero result.
    rows = {(0, 0): 0, (1, 0): 1, (0, 1): 1, (48, 18): 6,
            (MAX, 0): MAX, (0, MAX): MAX, (MAX, MAX): MAX,
            (MIN, 0): None, (MIN, -1): None, (-1, MIN): None}

    def add(a, b):
        value = math.gcd(a, b) if a >= 0 and b >= 0 else None
        rows.setdefault((a, b), value)

    edges = (MIN, MIN + 1, -2, -1, 0, 1, 2, 7, 16, 2**31 - 1, 2**31,
             2**53 - 1, 2**53, 2**53 + 1, 2**62, MAX - 1, MAX)
    for values in (edges, range(-3, 61)):
        for a in values:
            for b in values:
                add(a, b)
    # Consecutive Fibonacci pairs exercise long Euclidean chains.
    a, b = 0, 1
    while b <= MAX:
        add(a, b)
        add(b, a)
        a, b = b, a + b
    # Fixed-seed, 63-bit samples as well as inputs with known large factors.
    state = 0x7961766F
    for i in range(2048):
        state = (6364136223846793005 * state + 1442695040888963407) & MAX
        a = state
        state = (6364136223846793005 * state + 1442695040888963407) & MAX
        add(a, state)
        factor = 1 << (i % 63)
        add(a // factor * factor, state // factor * factor)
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
    data = "".join(f"{a} {b}\n" for a, b in rows).encode()
    actual = run(binary, work=work, data=data).split(b"\n")
    if len(actual) != len(rows) + 1 or actual[-1] != b"":
        raise AssertionError((binary.name, "wrong output framing", len(actual)))
    for i, (pair, value) in enumerate(rows.items()):
        expected = b"none" if value is None else str(value).encode()
        if actual[i] != expected:
            raise AssertionError((binary.name, i, pair, actual[i][:100], expected))
    print(binary.name, len(rows), "gcd pairs passed;",
          sum(v is None for v in rows.values()), "domain rejections", flush=True)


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

    reject("collision", "use std/math\nuse math\nfn main() {}", "E0011")
    reject("reverse", "use math\nuse std/math\nfn main() {}", "E0011", 1)
    reject("text", 'use std/math\nfn main() { let _x = math.gcd("3", 2) }', "E0001")
    reject("floatArg", "use std/math\nfn main() { let _x = math.gcd(3, 2.5) }", "E0001")
    reject("missingArg", "use std/math\nfn main() { let _x = math.gcd(3) }", "E0012")
    reject("extraArg", "use std/math\nfn main() { let _x = math.gcd(3, 1, 2) }", "E0012")
    reject("unwrap", "use std/math\nfn main() { let _x: int = math.gcd(1, 2) }", "E0001")
    reject("mixedArity", "use std/math\nfn main() {\n    let _x = math.gcd(1, 2)\n"
           "    println(math.sqrt(1, 2))\n}", "E0012", 4)
    entry = reject("missingImport", "fn main() { let _x = math.gcd(1, 2) }", "E0010", 1)
    before = entry.read_bytes()
    run(yavo, "fix", entry, "--json", work=work)
    if entry.read_bytes() != b"use std/math\n" + before:
        raise AssertionError("missing import not repaired exactly")
    run(yavo, "check", entry, work=work)
    print("missing import repair passed")


def check(yavo, gcc, work):
    # Standard imports must ignore these project files. A local module
    # named math must still work when imported without std/.
    (work / "std").mkdir()
    (work / "std/math.yv").write_bytes(b"must not be parsed\n")
    (work / "math.yv").write_bytes(b"pub fn gcd(s: str) -> int { return s.len() }\n")
    for stem, source in (
        ("local", 'use math\nfn main() { println(math.gcd("local")) }'),
        ("legacy", "use std/math\nfn main() { println(math.sqrt(math.pi)) }"),
        ("alone", "use std/math\nfn main() { println(math.gcd(12, 8) ?? -1) }"),
    ):
        control = work / (stem + ".yv")
        control.write_bytes((source + "\n").encode())
        run(yavo, "check", control, work=work)
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    info = json.loads(run(yavo, "allocations", "math.gcd", "--file", entry, "--json", work=work))
    if info["status"] != "no_alloc" or info["has_unknown"]:
        raise AssertionError(info)
    print("math.gcd no_alloc")
    diagnostics(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("math-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "probe.c", work / "math-asan-ubsan"
        run(yavo, "emit-c", entry, "-o", c, work=work)
        run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-DYV_ALLOC_CHECK",
            "-I", ROOT / "compiler/runtime", c, "-lm", "-o", binary, work=work)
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
    with tempfile.TemporaryDirectory(prefix="yv-math-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

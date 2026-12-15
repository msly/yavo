"""Portable, byte-exact std/fmt tests."""
import argparse
import json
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
    # Explicit controls, dense small values, power-of-two/hex digit transitions
    # (both signs), and a fixed-seed, full-width sample of signed 64-bit values.
    rows = {0: "0", 10: "a", -15: "-f", 16: "10", -255: "-ff",
            MIN: "-8000000000000000", MAX: "7fffffffffffffff"}
    for number in range(-256, 257):
        rows.setdefault(number, format(number, "x"))
    for exponent in range(64):
        for sign in (-1, 1):
            for delta in (-2, -1, 0, 1, 2):
                number = sign * (1 << exponent) + delta
                if MIN <= number <= MAX:
                    rows.setdefault(number, format(number, "x"))
    state = 0x7961766F
    for _ in range(4096):
        state = (6364136223846793005 * state + 1442695040888963407) % (1 << 64)
        number = state if state <= MAX else state - (1 << 64)
        rows.setdefault(number, format(number, "x"))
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
    data = "".join(str(number) + "\n" for number in rows).encode()
    actual = run(binary, work=work, data=data).split(b"\n")
    if len(actual) != len(rows) + 1 or actual[-1] != b"":
        raise AssertionError((binary.name, "wrong output framing", len(actual)))
    for i, (number, value) in enumerate(rows.items()):
        if actual[i] != value.encode():
            raise AssertionError((binary.name, i, number, actual[i][:100], value))
    print(binary.name, len(rows), "signed integers passed", flush=True)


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

    reject("collision", "use std/fmt\nuse fmt\nfn main() {}", "E0011")
    reject("reverse", "use fmt\nuse std/fmt\nfn main() {}", "E0011", 1)
    reject("text", 'use std/fmt\nfn main() { println(fmt.hex("ff")) }', "E0001")
    reject("decimal", "use std/fmt\nfn main() { println(fmt.hex(1.5)) }", "E0001")
    reject("missingArg", "use std/fmt\nfn main() { println(fmt.hex()) }", "E0012")
    reject("extraArg", "use std/fmt\nfn main() { println(fmt.hex(1, 2)) }", "E0012")
    reject("move", """use std/fmt
fn main() {
    let value = fmt.hex(-255)
    let words = [value]
    println(value.len())
}""", "E0402", 5)
    entry = reject("missingImport", "fn main() { println(fmt.hex(255)) }", "E0010", 1)
    before = entry.read_bytes()
    run(yavo, "fix", entry, "--json", work=work)
    if entry.read_bytes() != b"use std/fmt\n" + before:
        raise AssertionError("missing import not repaired exactly")
    run(yavo, "check", entry, work=work)
    print("missing import repair passed")


def check(yavo, gcc, work):
    # The standard import must not read either of these project files.
    (work / "std").mkdir()
    (work / "std/fmt.yv").write_bytes(b"must not be parsed\n")
    (work / "fmt.yv").write_bytes(b"pub fn hex(s: str) -> int { return s.len() }\n")
    local = work / "local.yv"
    local.write_bytes(b"use fmt\nfn main() { println(fmt.hex(\"local\")) }\n")
    run(yavo, "check", local, work=work)
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    info = json.loads(run(yavo, "allocations", "fmt.hex", "--file", entry, "--json", work=work))
    if info["status"] != "may_alloc":
        raise AssertionError(info)
    print("fmt.hex may_alloc")
    diagnostics(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("fmt-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "probe.c", work / "fmt-asan-ubsan"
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
    with tempfile.TemporaryDirectory(prefix="yv-fmt-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

"""Portable, byte-exact std/convert tests."""
import argparse
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MIN = -(1 << 63)
MAX = (1 << 63) - 1


def cases():
    rows = {
        "": None, "-": None, "+": None, "+1": None, "--1": None, "0x10": None,
        "-0Xf": None, "1_0": None, " 1": None, "1 ": None, "1\t": None,
        "1\0f": None, "1\r2": None, "１２": None, "１f": None, "Ω": None,
        "0": 0, "-0": 0, "000f": 15, "-fF": -255, "aBcD": 43981,
        "7fffffffffffffff": MAX, "-8000000000000000": MIN,
        "8000000000000000": None, "-8000000000000001": None,
        "FFFFFFFFFFFFFFFF": None, "10000000000000000": None,
    }

    def add(text):
        # Python's arbitrary-precision integer, with a strict ASCII lexical
        # check first: int(text, 16) would also allow '+', '0x', '_' and spaces.
        value = int(text, 16) if re.fullmatch(r"-?[0-9A-Fa-f]+", text) else None
        if value is not None and not MIN <= value <= MAX:
            value = None
        rows.setdefault(text, value)

    # All ASCII bytes except the wire delimiter (tested in the probe).
    for byte in range(128):
        if byte != 10:
            add("1" + chr(byte) + "0")
    # Signed boundaries, including all final digits either side of overflow.
    for bits in range(0, 69, 4):
        for delta in range(-17, 18):
            n = (1 << bits) + delta
            for sign in (1, -1):
                add(format(sign * n, "x"))
    state = 0x5961766F
    for i in range(4096):
        state = (6364136223846793005 * state + 1442695040888963407) % (1 << 64)
        value = state if state <= MAX else state - (1 << 64)
        add(format(value, "X" if i % 2 else "x"))
    zeros = "0" * 65537
    add(zeros + "7fffffffffffffff")
    add("-" + zeros + "8000000000000000")
    add("-" + zeros + "8000000000000001")
    add(zeros + "1z")
    add("f" * 65537)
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
    data = "".join(text + "\n" for text in rows).encode()
    actual = run(binary, work=work, data=data).split(b"\n")
    if len(actual) != len(rows) + 1 or actual[-1] != b"":
        raise AssertionError((binary.name, "wrong output framing", len(actual)))
    for i, (text, value) in enumerate(rows.items()):
        expected = b"none" if value is None else str(value).encode()
        if actual[i] != expected:
            raise AssertionError((binary.name, i, text[:60], actual[i][:100], expected))
    rejected = sum(value is None for value in rows.values())
    print(binary.name, len(rows), "inputs passed:", rejected, "none and",
          len(rows) - rejected, "fmt.hex round trips", flush=True)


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

    reject("collision", "use std/convert\nuse convert\nfn main() {}", "E0011")
    reject("reverse", "use convert\nuse std/convert\nfn main() {}", "E0011", 1)
    reject("integer", "use std/convert\nfn main() { let _n = convert.parseHex(15) }", "E0001")
    reject("boolean", "use std/convert\nfn main() { let _n = convert.parseHex(false) }", "E0001")
    reject("missingArg", "use std/convert\nfn main() { let _n = convert.parseHex() }", "E0012")
    reject("extraArg", 'use std/convert\nfn main() { let _n = convert.parseHex("1", 16) }', "E0012")
    reject("wrongResult", 'use std/convert\nfn main() { let _n: int = convert.parseHex("1") }', "E0001")
    reject("moved", """use std/convert
fn main() {
    let text = "42".toString()
    let _saved = [text]
    let _n = convert.parseHex(text)
}""", "E0402", 5)
    entry = reject("missingImport", 'fn main() { println(convert.parseHex("a") ?? -1) }', "E0010", 1)
    before = entry.read_bytes()
    run(yavo, "fix", entry, "--json", work=work)
    if entry.read_bytes() != b"use std/convert\n" + before:
        raise AssertionError("missing import not repaired exactly")
    run(yavo, "check", entry, work=work)
    print("missing import repair passed")


def check(yavo, gcc, work):
    # An embedded import must ignore project files; a project import stays local.
    (work / "std").mkdir()
    (work / "std/convert.yv").write_bytes(b"must not be parsed\n")
    (work / "convert.yv").write_bytes(b"pub fn parseHex(n: int) -> int { return n }\n")
    local = work / "local.yv"
    local.write_bytes(b"use convert\nfn main() { println(convert.parseHex(42)) }\n")
    run(yavo, "check", local, work=work)
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    info = json.loads(run(yavo, "allocations", "convert.parseHex", "--file", entry, "--json", work=work))
    if info["status"] != "no_alloc" or info["has_unknown"]:
        raise AssertionError(info)
    print("convert.parseHex no_alloc")
    diagnostics(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("convert-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "probe.c", work / "convert-asan-ubsan"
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
    with tempfile.TemporaryDirectory(prefix="yv-convert-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

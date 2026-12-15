"""Portable, byte-exact std/time tests."""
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
    # Python's divmod rounds down, independently of Yavo's truncating division.
    rows = {0: (0, 0), 1: (0, 1), -1: (-1, 999), 999: (0, 999),
            1000: (1, 0), -999: (-1, 1), -1000: (-1, 0), -1001: (-2, 999),
            MIN: (-9223372036854776, 192), MAX: (9223372036854775, 807)}
    for ms in range(-2001, 2002):
        rows.setdefault(ms, divmod(ms, 1000))
    # Check transitions around exact seconds near the signed endpoints,
    # the 32-bit Unix boundary, and the point where f64 loses precision.
    for edge in (MIN, MAX, 2**31 * 1000, -(2**31) * 1000, 2**53, -(2**53)):
        whole = (edge // 1000) * 1000
        for pivot in (edge, whole - 1000, whole, whole + 1000):
            for delta in (-2, -1, 0, 1, 2):
                ms = pivot + delta
                if MIN <= ms <= MAX:
                    rows.setdefault(ms, divmod(ms, 1000))
    state = 0x7961766F
    for _ in range(4096):
        state = (6364136223846793005 * state + 1442695040888963407) % (1 << 64)
        number = state if state <= MAX else state - (1 << 64)
        rows.setdefault(number, divmod(number, 1000))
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
    for i, (ms, (seconds, remainder)) in enumerate(rows.items()):
        expected = f"{seconds} {remainder}".encode()
        if actual[i] != expected or seconds * 1000 + remainder != ms or not 0 <= remainder < 1000:
            raise AssertionError((binary.name, i, ms, actual[i][:100], expected))
    print(binary.name, len(rows), "millisecond pairs passed", flush=True)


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

    reject("collision", "use std/time\nuse time\nfn main() {}", "E0011")
    reject("reverse", "use time\nuse std/time\nfn main() {}", "E0011", 1)
    reject("text", 'use std/time\nfn main() { let _x = time.splitUnixMillis("19") }', "E0001")
    reject("decimal", "use std/time\nfn main() { let _x = time.splitUnixMillis(1.5) }", "E0001")
    reject("missingArg", "use std/time\nfn main() { let _x = time.splitUnixMillis() }", "E0012")
    reject("extraArg", "use std/time\nfn main() { let _x = time.splitUnixMillis(1, 2) }", "E0012")
    reject("wrongResult", "use std/time\nfn main() { let _x: int = time.splitUnixMillis(0) }", "E0001")
    entry = reject("missingImport", "fn main() { let _x = time.splitUnixMillis(255) }", "E0010", 1)
    before = entry.read_bytes()
    run(yavo, "fix", entry, "--json", work=work)
    if entry.read_bytes() != b"use std/time\n" + before:
        raise AssertionError("missing import not repaired exactly")
    run(yavo, "check", entry, work=work)
    print("missing import repair passed")


def check(yavo, gcc, work):
    # The standard import must not read either of these project files.
    (work / "std").mkdir()
    (work / "std/time.yv").write_bytes(b"must not be parsed\n")
    (work / "time.yv").write_bytes(b"pub fn splitUnixMillis(s: str) -> int { return s.len() }\n")
    local = work / "local.yv"
    local.write_bytes(b"use time\nfn main() { println(time.splitUnixMillis(\"local\")) }\n")
    run(yavo, "check", local, work=work)
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    info = json.loads(run(yavo, "allocations", "time.splitUnixMillis", "--file", entry, "--json", work=work))
    if info["status"] != "no_alloc" or info["has_unknown"]:
        raise AssertionError(info)
    print("time.splitUnixMillis no_alloc")
    diagnostics(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("time-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "probe.c", work / "time-asan-ubsan"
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
    with tempfile.TemporaryDirectory(prefix="yv-time-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

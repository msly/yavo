"""Portable, byte-exact std/random tests."""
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
MODULUS = 2147483647
MULTIPLIER = 48271
STREAMS = (1, 42, MODULUS - 1, 1)  # Repeat seed 1 after interleaving others.
STEPS = 4096
SEED_ONE = (48271, 182605794, 1291394886, 1914720637, 2078669041,
            407355683, 1105902161, 854716505, 564586691, 1596680831)


def cases():
    # Explicit known values, both sides of the domain, and signed overflow
    # traps for a broken implementation that multiplies before validation.
    rows = {MIN: None, MAX: None, -1: None, 0: None, 1: 48271,
            MODULUS - 1: 2147435376, MODULUS: None, MODULUS + 1: None}
    for edge in (MIN, -MODULUS, 0, MODULUS, MAX // MULTIPLIER, MAX):
        for delta in range(-16, 17):
            n = edge + delta
            if MIN <= n <= MAX:
                rows.setdefault(n, n * MULTIPLIER % MODULUS if 0 < n < MODULUS else None)
    # Deterministic 31-bit sample, independent of the actual generator.
    n = 0x5961766F
    for _ in range(4096):
        n = (1664525 * n + 1013904223) % (1 << 31)
        rows.setdefault(n, n * MULTIPLIER % MODULUS if n else None)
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
    data = "".join(str(n) + "\n" for n in rows).encode()
    actual = run(binary, work=work, data=data).split(b"\n")
    if len(actual) != len(rows) + len(STREAMS) * STEPS + 1 or actual[-1] != b"":
        raise AssertionError((binary.name, "wrong output framing", len(actual)))
    for i, (n, value) in enumerate(rows.items()):
        expected = b"none" if value is None else str(value).encode()
        if actual[i] != expected:
            raise AssertionError((binary.name, n, actual[i][:100], expected))
    # Test refeeding the result inside Yavo against a closed-form reference
    # rather than advancing the Python oracle from the compiler's output.
    for j, seed in enumerate(STREAMS):
        for k in range(1, STEPS + 1):
            expected = seed * pow(MULTIPLIER, k, MODULUS) % MODULUS
            if seed == 1 and k <= len(SEED_ONE):
                expected = SEED_ONE[k - 1]
            line = actual[len(rows) + j * STEPS + k - 1]
            if line != str(expected).encode():
                raise AssertionError((binary.name, seed, k, line[:100], expected))
    print(binary.name, len(rows), "single steps and", len(STREAMS) * STEPS,
          "stream steps passed", flush=True)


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

    reject("collision", "use std/random\nuse random\nfn main() {}", "E0011")
    reject("reverse", "use random\nuse std/random\nfn main() {}", "E0011", 1)
    reject("text", 'use std/random\nfn main() { let _result = random.next("1") }', "E0001")
    reject("decimal", "use std/random\nfn main() { let _result = random.next(0.5) }", "E0001")
    reject("missingArg", "use std/random\nfn main() { let _result = random.next() }", "E0012")
    reject("extraArg", "use std/random\nfn main() { let _result = random.next(1, 2) }", "E0012")
    reject("wrongResult", "use std/random\nfn main() { let _result: int = random.next(1) }", "E0001")
    entry = reject("missingImport", "fn main() { let _result = random.next(1) }", "E0010", 1)
    before = entry.read_bytes()
    run(yavo, "fix", entry, "--json", work=work)
    if entry.read_bytes() != b"use std/random\n" + before:
        raise AssertionError("missing import not repaired exactly")
    run(yavo, "check", entry, work=work)
    print("missing import repair passed")


def check(yavo, gcc, work):
    # The standard import must not read either of these project files.
    (work / "std").mkdir()
    (work / "std/random.yv").write_bytes(b"must not be parsed\n")
    (work / "random.yv").write_bytes(b"pub fn next(s: str) -> int { return s.len() }\n")
    local = work / "local.yv"
    local.write_bytes(b"use random\nfn main() { println(random.next(\"local\")) }\n")
    run(yavo, "check", local, work=work)
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    info = json.loads(run(yavo, "allocations", "random.next", "--file", entry, "--json", work=work))
    if info["status"] != "no_alloc" or info["has_unknown"]:
        raise AssertionError(info)
    print("random.next no_alloc")
    diagnostics(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("random-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "probe.c", work / "random-asan-ubsan"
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
    with tempfile.TemporaryDirectory(prefix="yv-random-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

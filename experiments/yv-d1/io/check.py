"""Public-line-reader gate for an integrated YV-D1 self-host compiler."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def run(args, *, cwd, data=b"", expected=0):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    p = subprocess.run(args, input=data, capture_output=True, cwd=cwd, timeout=240, env=env)
    if p.returncode != expected or p.stderr:
        raise AssertionError((args, p.returncode, p.stdout[:500], p.stderr[:1000]))
    return p.stdout


def diagnostics(compiler, work):
    call = "let _ = io.readLineInto(&line) catch _ { return }"
    var = 'var line = "text".toString()'
    cases = [
        ("missingImport", f"fn main() {{ {var}\n {call} }}", "E0010", 2),
        ("notInout", f"use std/io\nfn main() {{ {var}\n {call.replace('&line', 'line')} }}", "E0001", 3),
        ("readonly", f"use std/io\nfn main() {{ let line = String{{}}\n {call} }}", "E0014", 3),
        ("wrongType", f"use std/io\nfn main() {{ var line = 0\n {call} }}", "E0001", 3),
        ("arity", "use std/io\nfn main() { let _ = io.readLineInto() catch _ { return } }", "E0012", 2),
        ("liveView", f"use std/io\nfn main() {{ {var}\n let s = line.trim()\n {call}\n println(s) }}", "E0102", 4),
        ("liveSplit", f'use std/io\nfn main() {{ {var}\n let a = line.split(" ")\n {call}\n println(a[0]) }}', "E0102", 4),
        ("moved", f"use std/io\nfn main() {{ {var}\n let a = [line]\n {call}\n println(a.len()) }}", "E0402", 4),
        ("result", f"use std/io\nfn main() {{ {var}\n {call.replace('let _', 'let _n: int')} }}", "E0001", 3),
        ("wrongError", "use std/io\nfn read(s: inout String) -> bool ! io.ReadError { return try io.readLineInto(&s) }\nfn main() {}", "E0001", 2),
    ]
    for name, contents, code, line in cases:
        path = work / (name + ".yv")
        path.write_bytes((contents + "\n").encode())
        report = json.loads(run([compiler, "check", path, "--json"], cwd=work, expected=1))
        actual = [(Path(d["file"]).name, d["code"], d["line"]) for d in report["diagnostics"]
                  if d["severity"] == "ERROR"]
        if actual != [(path.name, code, line)]:
            raise AssertionError((name, actual, report))
    print(f"{len(cases)} expected diagnostics passed", flush=True)


def matrix():
    yield b"", b"eof\n"
    yield b"\n", b"[]\neof\n"
    yield b"\n\r\nalpha\nbeta\r\nz\r", b"[]\n[]\n[alpha]\n[beta]\n[z\r]\neof\n"
    yield b"one\ntwo", b"[one]\n[two]\neof\n"
    yield b" \x00\x1a \r\r\n", b"[ \x00\x1a \r]\neof\n"
    yield b"seen\nab\xff\n", b"[seen]\nutf8:2\n"
    yield b"\xf0\x9f", b"utf8:0\n"
    block = b"q" * 65535
    yield block + b"\r\n", b"[" + block + b"]\neof\n"
    yield block + b"\xe2\x82", b"utf8:65535\n"
    long_line = block + "🙂".encode() + b"x" * (1024 * 1024)
    yield long_line + b"\nend\n", b"[" + long_line + b"]\n[end]\neof\n"
    yield b"1234567\n" * 100000, b"[1234567]\n" * 100000 + b"eof\n"


def exercise(binary, work):
    for i, (data, want) in enumerate(matrix(), 1):
        got = run([binary], data=data, cwd=work)
        if got != want:
            raise AssertionError((binary, i, len(got), len(want), got[:100], want[:100]))
    print(f"{binary.name}: {i} stream cases passed", flush=True)


def check(compiler, cc, work):
    source = work / "probe.yv"
    shutil.copyfile(HERE / source.name, source)
    report = json.loads(run([compiler, "check", source, "--json"], cwd=work))
    if report["diagnostics"]:
        raise AssertionError(report)
    info = json.loads(run([compiler, "allocations", "next", "--file", source, "--json"], cwd=work))
    if info["status"] != "may_alloc" or info["has_unknown"]:
        raise AssertionError(info)
    print("readLineInto is explicitly may_alloc", flush=True)
    diagnostics(compiler, work)
    for mode, flags in (("debug", []), ("release", ["--release"])):
        binary = work / ("reader-" + mode + (".exe" if os.name == "nt" else ""))
        run([compiler, "build", source, "-o", binary, *flags], cwd=work)
        exercise(binary, work)
    if cc:
        c, binary = work / "reader.c", work / "reader-sanitized"
        run([compiler, "emit-c", source, "-o", c], cwd=work)
        run([cc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
             "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-DYV_ALLOC_CHECK",
             "-I", ROOT / "compiler/runtime", c, "-pthread", "-lm", "-o", binary], cwd=work)
        symbols = run(["nm", "-u", binary], cwd=work)
        for marker in (b"__asan_report_", b"__ubsan_handle_"):
            if marker not in symbols:
                raise AssertionError(("missing instrumentation", marker))
        exercise(binary, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux: additionally check generated C with GCC ASan/UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-d1-io-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp))

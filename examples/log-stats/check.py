"""Exercise the log-stats executable, not a Python implementation of the parser."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "main.yv"
USAGE = b"usage: log-stats -\n"
READ_FAILURE = (1, b"", b"error: read\n")
NORMAL = ("-",)
STRICT = ("--strict", "-")


def report(debug=0, info=0, warn=0, errors=0, malformed=0, code=0):
    out = f"DEBUG={debug} INFO={info} WARN={warn} ERROR={errors} malformed={malformed}\n"
    return code, out.encode(), b""


def cases():
    # A help/usage request must not touch even a broken input stream.
    yield ("--help",), b"\xff", (0, USAGE, b"")
    for args in ((), ("app.log",), ("--other",), ("--strict",), ("-", "-"),
                 ("--help", "-"), ("--strict", "app.log"), ("-", "--strict")):
        yield args, b"\xff", (2, b"", USAGE)
    yield NORMAL, b"", report()
    yield NORMAL, b"\r\n\n\n", report(malformed=3)
    yield NORMAL, b"DEBUG a\r\nINFO b\nWARN c\r\nERROR d", report(1, 1, 1, 1)
    yield NORMAL, b"INFO a\nINFO b\nINFO c\n", report(info=3)
    yield NORMAL, b"info x\nWARN\n WARN x\nINFO\tmsg\nERROR \r\n", report(malformed=5)
    yield NORMAL, b"INFO  \nERROR \x00\nDEBUG \t\nWARN \r", report(1, 1, 1, 1)
    yield NORMAL, "INFO 雪\n\ufeffINFO x\nERROR 💻".encode(), report(info=1, errors=1, malformed=1)
    yield STRICT, b"INFO valid\n", report(info=1)
    yield STRICT, b"oops\nINFO valid\n\n", report(info=1, malformed=2, code=3)
    for data in (b"\xff", b"INFO good\nWARN bad\xe4\xb8", b"BAD \xed\xa0\x80\n"):
        yield NORMAL, data, READ_FAILURE
    yield STRICT, b"bad\nERROR good\n\xff\n", READ_FAILURE
    # CR/LF or a UTF-8 scalar split across a 64 KiB read boundary.
    prefix = b"DEBUG " + b"x" * (65_535 - len(b"DEBUG "))
    yield NORMAL, prefix + b"\r\nWARN next", report(debug=1, warn=1)
    yield NORMAL, prefix + "💻\n\n".encode(), report(debug=1, malformed=1)
    yield NORMAL, prefix + b"\xf0\x9f", READ_FAILURE
    yield NORMAL, b"WARN " + b"x" * 2_097_152 + b"\n\nINFO end", report(info=1, warn=1, malformed=1)
    yield NORMAL, b"ERROR a b c\nBAD\n" * 100_000, report(errors=100_000, malformed=100_000)


def check_run(binary, args, expected, **kwargs):
    proc = subprocess.run([binary, *args], capture_output=True, timeout=120, **kwargs)
    out, err = proc.stdout, proc.stderr
    if os.name == "nt":
        out, err = out.replace(b"\r\n", b"\n"), err.replace(b"\r\n", b"\n")
    actual = proc.returncode, out, err
    if actual != expected:
        raise AssertionError((binary, args, expected, actual))


def exercise(binary, work):
    data_file = work / "input.log"
    for count, (args, data, expected) in enumerate(cases(), 1):
        # A real redirected file permits deterministic full-size reads.
        data_file.write_bytes(data)
        with data_file.open("rb") as stream:
            check_run(binary, args, expected, stdin=stream)
    check_run(binary, NORMAL, report(info=1, warn=1), input=b"INFO pipe\r\nWARN end")
    count += 1
    if sys.platform == "linux":
        fd = os.open(work, os.O_RDONLY | os.O_DIRECTORY)
        try:
            check_run(binary, NORMAL, READ_FAILURE, stdin=fd)  # read(2) returns EISDIR
        finally:
            os.close(fd)
        count += 1
    print(f"{binary.name}: {count} cases passed", flush=True)


def check(compiler, work, sanitize_cc):
    subprocess.run([compiler, "check", SOURCE], check=True, cwd=work, timeout=120)
    for name, flags in (("debug", []), ("release", ["--release"])):
        binary = work / ("log-stats-" + name + (".exe" if os.name == "nt" else ""))
        subprocess.run([compiler, "build", SOURCE, "-o", binary, *flags],
                       check=True, cwd=work, timeout=300)
        exercise(binary, work)
    if sanitize_cc:
        source = work / "log.c"
        binary = work / "log-stats-sanitized"
        subprocess.run([compiler, "emit-c", SOURCE, "-o", source], check=True, cwd=work, timeout=120)
        subprocess.run([sanitize_cc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer",
                        "-fno-pie", "-no-pie", "-fsanitize=address,undefined",
                        "-DYV_ALLOC_CHECK", "-I", HERE.parents[1] / "compiler/runtime",
                        source, "-o", binary], check=True, cwd=work, timeout=300)
        exercise(binary, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux only: also run generated C under GCC ASan/UBSan")
    options = parser.parse_args()
    os.environ.update(YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                      UBSAN_OPTIONS="halt_on_error=1")
    with tempfile.TemporaryDirectory(prefix="yv-log-") as d:
        check(options.compiler.resolve(), Path(d).resolve(), options.sanitize_cc)

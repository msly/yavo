"""Compare Yavo output bytes with Python csv and the existing csv-check parser."""
import argparse
import csv
import io
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def fixtures():
    # csv-check requires at least one field, disallows bare CR, control
    # bytes and initial BOM. The general writer must preserve these too.
    yield [], False
    pieces = ("", "a", " a ", ",", '"', "\n", "\r\n", "\t", "雪🙂", '"a,\nb"')
    for n in range(1, 4):
        for row in itertools.product(pieces, repeat=n):
            yield row, True
    for cell in ("\0", "\ufeff", "\x7f", "\x01", "\r", "a\rb", "\r\r\n"):
        yield [cell], False
        yield ["", cell, cell, ""], False
    yield ["=1+1", "+(", "@x", "-1", "001", "1e-300"], True
    yield ['"' * 65537, "💻" * 32769, "\n"], True
    yield ["x" * 2_097_152 + ',"\n', ""], True


def reference():
    wire = io.StringIO()
    expected = io.StringIO()
    round_trips = 0
    for count, (row, compatible) in enumerate(fixtures(), 1):
        round_trips += compatible
        print(len(row) if compatible else -len(row), file=wire)
        for value in row:
            print(json.dumps(value, ensure_ascii=False), file=wire)
        # Force Python to quote bare CR, then change only this record's
        # terminator to LF. Do not translate newlines inside the cells.
        record = io.StringIO(newline="")
        csv.writer(record, lineterminator="\r\n").writerow(row)
        expected.write(record.getvalue()[:-2] + "\n")
    return wire.getvalue().encode(), expected.getvalue().encode(), count, round_trips


def exercise(binary, fixture):
    wire, expected, rows, parsed = fixture
    p = subprocess.run([binary], input=wire, capture_output=True, timeout=120)
    if (p.returncode, p.stdout, p.stderr) != (0, expected, b""):
        first = next((i for i, (a, b) in enumerate(zip(p.stdout, expected)) if a != b),
                     min(len(p.stdout), len(expected)))
        raise AssertionError((binary, p.returncode, first, p.stdout[first:first+50],
                              expected[first:first+50], p.stderr[:500]))

    def write_failure(fd):
        p = subprocess.run([binary], input=b'1\n"x"\n', stdout=fd, stderr=subprocess.PIPE, timeout=10)
        if (p.returncode, p.stderr) != (1, b"write error\n"):
            raise AssertionError((binary, p.returncode, p.stderr[:500]))

    if sys.platform == "linux":
        with open("/dev/full", "wb") as full:
            write_failure(full)
    if os.name == "posix":
        read, write = os.pipe()
        os.close(read)
        with os.fdopen(write, "wb") as closed:
            write_failure(closed)
    print(f"{binary.name}: {rows} rows, {parsed} csv-check round trips; "
          f"write failure checks passed where supported", flush=True)


def check(compiler, work, local, gcc):
    fixture = reference()
    mod = "csv" if local else "std/csv"
    if local:
        shutil.copyfile(ROOT / "std/csv.yv", work / "csv.yv")
    shutil.copyfile(ROOT / "examples/csv-check/parser.yv", work / "parser.yv")
    probe = work / "probe.yv"
    source = (HERE / "probe.yv").read_text(encoding="utf-8")
    if local:
        source = source.replace("use std/{csv, io, json, os}", "use csv\nuse std/{io, json, os}")
    probe.write_text(source, encoding="utf-8")
    subprocess.run([compiler, "check", probe], check=True, cwd=work, timeout=60)

    def reject(body, code):
        bad = work / "bad.yv"
        bad.write_text(f"use {mod}\nfn main() {{\n{body}\n}}\n", encoding="utf-8")
        p = subprocess.run([compiler, "check", bad, "--json"], cwd=work,
                           capture_output=True, timeout=30)
        errors = [(Path(d["file"]).name, d["code"]) for d in json.loads(p.stdout)["diagnostics"]
                  if d["severity"] == "ERROR"]
        if p.returncode != 1 or errors != [(bad.name, code)]:
            raise AssertionError((body, p.stdout, p.stderr))

    reject("let _v = csv.encodeRow(1)", "E0001")
    reject("let _v = csv.encodeRow()", "E0012")
    reject("let cells: Vec[int] = []\ncsv.writeRow(cells) catch _ { return }", "E0001")
    reject("let cells: Vec[String] = []\nlet _v: () = csv.writeRow(cells)", "E0001")
    reject("let cells: Vec[String] = []\ncsv.writeRow(cells)", "E0001")
    print("5 compile rejects passed", flush=True)
    for mode, flags in (("debug", []), ("release", ["--release"])):
        binary = work / ("csv-" + mode + (".exe" if os.name == "nt" else ""))
        subprocess.run([compiler, "build", probe, "-o", binary, *flags],
                       check=True, cwd=work, timeout=300)
        exercise(binary, fixture)
    if gcc:
        c = work / "probe.c"
        binary = work / "csv-asan-ubsan"
        subprocess.run([compiler, "emit-c", probe, "-o", c], check=True, cwd=work, timeout=120)
        subprocess.run([gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie",
                        "-no-pie", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime", c, "-o", binary],
                       check=True, cwd=work, timeout=300)
        symbols = subprocess.check_output(["nm", "-u", binary], timeout=30)
        if not all(marker in symbols for marker in (b"__asan_report_", b"__ubsan_handle_")):
            raise AssertionError("missing sanitizer instrumentation")
        exercise(binary, fixture)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--local-module", action="store_true", help="bootstrap with a local csv module")
    parser.add_argument("--sanitize-cc", help="Linux GCC with ASan and UBSan")
    args = parser.parse_args()
    os.environ.update(YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                      UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    with tempfile.TemporaryDirectory(prefix="yv-d2-csv-") as temp:
        check(args.compiler.resolve(), Path(temp).resolve(), args.local_module, args.sanitize_cc)

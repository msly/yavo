"""Check the public lazy API against both the eager methods and a byte oracle."""
import argparse
import itertools
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SUFFIX = ".exe" if os.name == "nt" else ""
NAMES = ("nextLine", "nextSplit")
SEPARATORS = (b"", b" ", b"::", "雪".encode(), b"aa", b"\n")


def run(*args, cwd, data=b"", rc=0):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    p = subprocess.run(args, input=data, cwd=cwd, capture_output=True, env=env, timeout=240)
    if p.returncode != rc or p.stderr:
        raise AssertionError((args, p.returncode, p.stdout[:800], p.stderr[:1000]))
    return p.stdout


def cases():
    # Give the consumer exactly one raw input per run. No newline conversion.
    for n in range(4):
        for letters in itertools.product("a\r\n雪", repeat=n):
            yield "".join(letters).encode()
    yield b"::a::::b::"
    yield b" :: \t\0aa\0 ::"
    yield "🌲雪中雪🌲雪".encode()
    yield "e\u0301é\v\f\u2028\n".encode()
    yield b"INFO a\r\nWARN b\n\nERROR c\r"
    yield b"aaaaa::a"
    yield b"x" * 1048577 + b"\r\nend"
    yield "WARN 雪::x\r\n".encode() * 32768 + b"last"


def frames(pieces):
    return b"".join(str(len(piece)).encode() + b":" + piece for piece in pieces) + b"|"


def oracle(data):
    # Unlike bytes.splitlines(), only LF is a delimiter, and a lone CR at
    # end of input survives. No line is started by a trailing newline.
    parts = data.split(b"\n")
    rows = [row.removesuffix(b"\r") for row in parts[:-1]]
    if parts[-1]:
        rows.append(parts[-1])
    return frames(rows) + b"".join(
        frames(data.split(sep) if sep else [data]) for sep in SEPARATORS
    )


def run_cases(binary, work):
    for count, data in enumerate(cases(), start=1):
        expected = oracle(data)
        actual = run(binary, cwd=work, data=data)
        if actual != expected:
            pos = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                       min(len(actual), len(expected)))
            raise AssertionError((binary, count, data[:50], pos, actual[pos:pos+40], expected[pos:pos+40]))
    print(binary.name, count, "raw inputs x 7 traversals passed", flush=True)


def rejections(yavo, work):
    def reject(member, kind, body, code, line):
        entry = work / (member + "_" + kind + ".yv")
        entry.write_bytes(("use std/{iter, strings}\n" + body + "\n").encode())
        data = json.loads(run(yavo, "check", entry, "--json", rc=1, cwd=work))
        errors = [(Path(d["file"]).name, d["code"], d["line"])
                  for d in data["diagnostics"] if d["severity"] == "ERROR"]
        if errors != [(entry.name, code, line)]:
            raise AssertionError((entry, data))
        print(member, kind, code, line)

    for name in NAMES:
        call = 'strings.' + name + '(text, ' + ('sep, ' if name == "nextSplit" else '') + '&c)'
        reject(name, "escape", """fn bad() -> ?str of static {
    let text = "x:y".toString()
    let sep = ":"
    var c = Cursor{}
    return """ + call + """
}
fn main() {}""", "E0303", 6)
        reject(name, "source", """fn bad(text: str, sep: str) -> ?str of sep {
    var c = Cursor{}
    return """ + call + """
}
fn main() {}""", "E0303", 4)
        reject(name, "mutate", """fn main() {
    var text = "x:y".toString()
    let sep = ":"
    var c = Cursor{}
    let part = """ + call + """
    text.push("!")
    println(part ?? "missing")
}""", "E0102", 7)


def count_allocations(yavo, work, cc):
    c, binary = work / "cost.c", work / "cost"
    run(yavo, "emit-c", HERE / "cost.yv", "-o", c, cwd=work)
    run(cc, "-std=c17", "-O2", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK",
        "-I", ROOT / "compiler/runtime", c, HERE / "count.c", "-o", binary,
        "-Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc", "-pthread", "-lm", cwd=work)
    data = b"INFO a b c\r\nWARN x y\nDEBUG x\nERROR x\n" * 8192 + b"WARN end"
    expected = str((4 + 4 + 5 + 5) * 8192 + 4).encode() + b"\n"
    counts = {"eager": [], "lazy": []}
    for i in range(5):
        for mode in (("eager", "lazy") if i % 2 == 0 else ("lazy", "eager")):
            result = subprocess.run([binary, mode], input=data, cwd=work,
                                    capture_output=True, timeout=60, check=True)
            match = re.fullmatch(rb"alloc_calls=([0-9]+)\n", result.stderr)
            if result.stdout != expected or not match:
                raise AssertionError((mode, result.stdout[:100], result.stderr[:100]))
            counts[mode].append(int(match[1]))
    if min(counts["eager"]) < 32769 or max(counts["lazy"]) * 10 > min(counts["eager"]) * 7:
        raise AssertionError(("allocation instrumentation or lazy regression", counts))
    print("allocation requests over 32,769 lines (not timings):", counts, flush=True)


def check(yavo, work, cc, baseline):
    entry = work / "probe.yv"
    entry.write_bytes((HERE / entry.name).read_bytes())
    report = json.loads(run(yavo, "check", entry, "--json", cwd=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    for name in NAMES:
        info = json.loads(run(yavo, "allocations", "strings." + name, "--file", entry, "--json", cwd=work))
        if info["status"] != "no_alloc" or info["has_unknown"]:
            raise AssertionError((name, info))
        print("strings." + name, "no_alloc", flush=True)
    rejections(yavo, work)

    # An old client may have its own Cursor: iter is a dependency, not a
    # new name in the public scope of an existing std/strings import.
    legacy = work / "legacy.yv"
    legacy.write_bytes((HERE / legacy.name).read_bytes())
    run(yavo, "check", legacy, cwd=work)
    binary = work / ("legacy-current" + SUFFIX)
    run(yavo, "build", legacy, "-o", binary, "--release", cwd=work)
    run_cases(binary, work)
    if baseline:
        binary = work / ("legacy-baseline" + SUFFIX)
        run(baseline, "build", legacy, "-o", binary, "--release", cwd=work)
        run_cases(binary, work)
    for label, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("lazy-" + label + SUFFIX)
        run(yavo, "build", entry, "-o", binary, *flags, cwd=work)
        run_cases(binary, work)
    if cc:
        c, binary = work / "probe.c", work / "lazy-asan-ubsan"
        run(yavo, "emit-c", entry, "-o", c, cwd=work)
        run(cc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-DYV_ALLOC_CHECK",
            "-I", ROOT / "compiler/runtime", c, "-o", binary, cwd=work)
        symbols = run("nm", "-u", binary, cwd=work)
        for marker in (b"__asan_report_", b"__ubsan_handle_"):
            if marker not in symbols:
                raise AssertionError(("missing instrumentation", marker))
        run_cases(binary, work)
        count_allocations(yavo, work, cc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--baseline", type=Path, help="old compiler for frozen eager behavior")
    parser.add_argument("--sanitize-cc", help="Linux GCC, run generated C under ASan/UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-d1-iter-") as tmp:
        check(args.compiler.resolve(), Path(tmp).resolve(), args.sanitize_cc,
              args.baseline.resolve() if args.baseline else None)

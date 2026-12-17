"""Differential checks for the public readTextChunk API and search matcher."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CHUNK = 65536
LIMIT = 8 * 1024 * 1024


def fixtures():
    yield b"", ""
    yield b"\n\r\n\r\r\nend\r", ""
    yield b"aa\naaab\na\na\n", "aa"
    yield b"hit\nhit HIT hit\r\nHIT\nhit", "hit"
    yield "e\u0301\u2028abc\né\r\né".encode(), "é"
    yield b"left\nright", "left\nright"
    yield b"last\r", "\r"
    yield b"abc\r\nabc\r\r\n", "\r"
    yield b"a" * (CHUNK - 1) + b"\r\nlast", "\r"
    yield b"a" * (CHUNK - 1) + b"\r\r\nlast", "\r"
    yield b"a" * (CHUNK - 2) + b"needle\n", "needle"
    for n in range(1, 5):
        yield b"x" * (CHUNK - n) + "🙂雪🙂\n雪".encode(), "🙂雪"
    yield b"\n" * (CHUNK + 1) + b"hit", "hit"
    yield b"hit\n" * 257, "hit"
    for invalid in (b"\0", b"\xff", b"\xc0\x80", b"\xed\xa0\x80", b"\xe2\x82"):
        yield b"hit\r\nmore hit" + invalid, "hit"
    yield b"hit\n" + b"a" * (CHUNK - 5) + b"\xe2\x82\x7f", "hit"
    yield b"x" * CHUNK + b"\0", "x"
    for suffix in (b"", b"\n", b"\r\n", b"\r", b"x\n"):
        yield b"hit\n" + b"x" * LIMIT + suffix, "hit"
    # With the CR exactly at a chunk end, the next byte decides the limit.
    for suffix in (b"\n", b"", b"X\n"):
        yield b"hi\n" + b"y" * (CHUNK - 5) + b"\n" + b"a" * LIMIT + b"\r" + suffix, "hi"
    yield b"a" * (LIMIT - 1) + b"\r\r\n", "\r"


def oracle(data, needle, count):
    rows = data.split(b"\n")
    hits = 0
    records = []
    for number, value in enumerate(rows, 1):
        if number < len(rows):
            value = value.removesuffix(b"\r")
        elif not value:
            break
        if b"\0" in value:
            return b"".join(records), -4
        try:
            value.decode("utf-8")
        except UnicodeDecodeError:
            return b"".join(records), -3
        if len(value) > LIMIT:
            return b"".join(records), -5
        if needle.encode() in value:
            hits += 1
            if not count:
                records.append(f"target:{number}:".encode() + value + b"\n")
    if count:
        return f"target:{hits}\n".encode(), hits
    return b"".join(records), hits


def exercise(binary, work):
    target = work / "target"
    passed = 0

    def check(args, output, error, stdout=subprocess.PIPE):
        nonlocal passed
        p = subprocess.run([binary, *map(str, args)], cwd=work, stdout=stdout,
                           stderr=subprocess.PIPE, timeout=20)
        if (p.returncode, p.stdout, p.stderr) != (0, output, error):
            raise AssertionError((binary, args, passed, p.returncode,
                                  (p.stdout or b"")[:80], (output or b"")[:80],
                                  p.stderr[:500], error))
        passed += 1

    for data, needle in fixtures():
        target.write_bytes(data)
        for mode in ("rows", "count"):
            expected, status = oracle(data, needle, mode == "count")
            for route in ("serial", "queue"):
                check(("target", needle, mode, route), expected, f"status={status}\n".encode())

    target.write_bytes(b"hit\n")
    for mode in ("rows", "count"):
        check(("target", "hit", mode, "closed"), b"", b"status=-2\n")
        if Path("/dev/full").exists():
            with open("/dev/full", "wb") as full:
                check(("target", "hit", mode, "serial"), None, b"status=-2\n", full)

    for bad in ("missing", "."):
        check(("chunk", bad, 0, 4), b"", b"io:true\n")
        check((bad, "hit", "count", "queue"), b"", b"status=-1\n")
    if os.name == "posix":
        (work / "alias").symlink_to("target")
        os.mkfifo(work / "pipe")
        for bad in ("alias", "pipe", "/dev/null"):
            check(("chunk", bad, 0, 4), b"", b"io:true\n")
        (work / "alias").unlink()
        (work / "pipe").unlink()

    check(("bad-path", "x", 0, 4), b"", b"path\n")
    for off, cap in ((-1, 4), (0, -1), (0, 3)):
        check(("bad-path", "x", off, cap), b"", b"limit\n")
    face = "🙂".encode()
    target.write_bytes(b"x" + face + b"\0y\xff")
    for off, cap, expected in ((0, 4, b"x"), (1, 4, face), (5, 4, b"\0y"),
                               (0, 2**63 - 1, b"x" + face + b"\0y"), (8, 4, b"")):
        check(("chunk", "target", off, cap), expected, b"")
    for off in (2, 3, 4, 7):
        check(("chunk", "target", off, 4), b"", f"utf8:{off}\n".encode())
    target.write_bytes(b"x" * (CHUNK + 4))
    check(("chunk", "target", 0, 2**63 - 1), b"x" * CHUNK, b"")
    print(f"{binary.name}: {passed} matches, read and failure-path checks passed", flush=True)


def verify(yavo, work, cc, cc_only):
    def run(*args):
        subprocess.run(args, check=True, cwd=work, timeout=240)

    entry = work / "probe.yv"
    shutil.copyfile(HERE / "probe.yv", entry)
    shutil.copyfile(ROOT / "examples/yv-search/matcher.yv", work / "matcher.yv")
    run(yavo, "check", entry)
    for args in ('1, 0, 4', '"x", "bad", 4', '"x", 0, false'):
        bad = work / "reject.yv"
        bad.write_text("use std/fs\nfn main() {\n"
                       f"    let _ = fs.readTextChunk({args}) catch _ {{ return }}\n"
                       "}\n", encoding="utf-8")
        p = subprocess.run([yavo, "check", bad, "--json"], cwd=work,
                           capture_output=True, timeout=20)
        if p.returncode != 1 or [d["code"] for d in json.loads(p.stdout)["diagnostics"]] != ["E0001"]:
            raise AssertionError((args, p.returncode, p.stdout, p.stderr))
    print("readTextChunk: 3 E0001 rejections passed", flush=True)
    if not cc_only:
        for label, flags in (("debug", ()), ("release", ("--release",))):
            binary = work / (label + (".exe" if os.name == "nt" else ""))
            run(yavo, "build", entry, "-o", binary, *flags)
            exercise(binary, work)
    if not cc:
        return
    source = work / "probe.c"
    run(yavo, "emit-c", entry, "-o", source)
    common = (cc, "-std=c17", "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime",
              source, "-pthread", "-lm")
    binary = work / "gcc"
    run(*common, "-O2", "-o", binary)
    exercise(binary, work)
    binary = work / "asan-ubsan"
    run(*common, "-O1", "-g", "-no-pie", "-fno-omit-frame-pointer",
        "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-o", binary)
    exercise(binary, work)

    # Same input length, channel-free count path. Every record matches;
    # direct allocation requests must depend on chunks, not row count.
    binary = work / "alloc"
    run(*common, "-O2", ROOT / "experiments/yv-d1/iter/count.c",
        "-Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc", "-o", binary)
    counts = []
    for data in (b"x" * (CHUNK - 1) + b"\n", b"x\n" * (CHUNK // 2)):
        (work / "target").write_bytes(data)
        p = subprocess.run([binary, "target", "x", "count", "serial"], check=True,
                           cwd=work, capture_output=True, timeout=20)
        if p.stdout != b"target:" + str(data.count(b"\n")).encode() + b"\n":
            raise AssertionError(p.stdout)
        counts.append(int(p.stderr.split(b"alloc_calls=")[1]))
    if not 0 < counts[0] == counts[1] < 100:
        raise AssertionError(counts)
    print("allocation requests (1 / 32,768 matching rows):", counts, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--cc", help="also run Linux GCC and generated C sanitizer checks")
    parser.add_argument("--cc-only", action="store_true", help="skip native Zig builds")
    opts = parser.parse_args()
    if opts.cc_only and not opts.cc:
        parser.error("--cc-only requires --cc")
    os.environ.update(YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                      UBSAN_OPTIONS="halt_on_error=1")
    with tempfile.TemporaryDirectory(prefix="yv-d3-match-") as tmp:
        verify(opts.compiler.resolve(), Path(tmp).resolve(), opts.cc, opts.cc_only)

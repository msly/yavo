"""Check the public JSON string module; --local-module is for bootstrap only."""
import argparse
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def cases():
    # The host is only an independent oracle; the executable under test
    # parses, encodes and re-parses every valid token in Yavo.
    def good(token):
        value = json.loads(token)
        canonical = json.dumps(value, ensure_ascii=False).encode()
        return token.encode(), value.encode(), b"ok " + canonical

    def bad(token, code, offset):
        return token, b"", f"err {code} {offset}".encode()

    for text in ("", "plain", "🍀", "中é", "\x00\x7f", "\ufeff", "a\r\nb",
                 "🙂a" * 16385, "x" * 131073 + '"', "\u2028\u2029",
                 "".join(chr(i) for i in range(128))):
        for ascii_only in (False, True):
            yield good(json.dumps(text, ensure_ascii=ascii_only))
    yield good(r'"\"\\\/\b\f\n\r\t\u0000\u001F"')
    yield good(r'"\ud800\udc00\uDBFF\uDFFF\uD83d\ude03"')
    # Every non-surrogate BMP scalar, including UTF-8 width boundaries.
    yield good('"' + "".join(f"\\u{i:04x}" for i in range(65536)
                              if not 0xD800 <= i <= 0xDFFF) + '"')
    for i in range(1024):
        # Exercise every high and low unit both in a pair and in isolation.
        hi, lo = 0xD800 + i, 0xDFFF - i
        yield good(f'"\\u{hi:04X}\\u{lo:04x}"')
        yield bad(f'"\\u{hi:04x}"'.encode(), "surrogate", 1)
        yield bad(f'"\\u{lo:04X}"'.encode(), "surrogate", 1)

    rng = random.Random(0x5961766F)
    alphabet = [*range(128), 0x7FF, 0x800, 0xD7FF, 0xE000, 0xFFFF, 0x10000, 0x10FFFF]
    for i in range(1024):
        scalars = rng.choices(alphabet, k=rng.randrange(1, 80))
        scalars.append(rng.randrange(0x10000, 0x110000))
        yield good(json.dumps("".join(map(chr, scalars)), ensure_ascii=bool(i % 2)))

    for token in (b"", b'x', b'null', b' \t"hi"', b'\xef\xbb\xbf""'):
        yield bad(token, "opening-quote", 0)
    for token in (b'"', b'"abcdef', b'"\\"', b'"\\u0041', b'"\\ud800\\udc00'):
        yield bad(token, "closing-quote", len(token))
    for token in (b'""x', b'"" ', b'""\r\n', b'""""'):
        yield bad(token, "trailing", 2)
    for code in range(32):
        yield bad(b'"a' + bytes([code]) + b'"', "control", 2)
    for code in range(128):
        if code not in b'"\\/bfnrtu':
            yield bad(b'"a\\' + bytes([code]) + b'"', "escape", 3)
    yield bad(b'"a\\', "escape", 3)
    yield bad('"é中\\x"'.encode(), "escape", 7)
    yield bad('"🙂"tail'.encode(), "trailing", 6)
    for prefix in (b'"\\u', b'"\\uD800\\u'):
        for i in range(4):
            truncated = prefix + b"0" * i
            for suffix in (b"", b'"', b'Z00"', "🙂".encode()):
                yield bad(truncated + suffix, "hex", len(truncated))
    for suffix in (b"", b'"', b'x"', b'\\t"', b'\\u1234"', b'\\ud800"'):
        yield bad(b'"z\\udbad' + suffix, "surrogate", 2)
    for malformed in (b"\x80", b"\xc0\x80", b"\xe0\x80\x80", b"\xed\xa0\x80",
                      b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80", b"\xff",
                      b"\xe2(", b"\xe2\x82", b"\xf0\x90\x80"):
        yield bad(b'"aa' + malformed, "utf8", 3)
    yield bad(b'not-json\xff', "utf8", 8)


def run(*args, work, rc=0):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    child = subprocess.run(args, cwd=work, capture_output=True, timeout=240, env=env)
    if child.returncode != rc or child.stderr:
        raise AssertionError((args, child.returncode, child.stderr[:1500], child.stdout[:800]))
    return child.stdout.replace(b"\r\n", b"\n") if os.name == "nt" else child.stdout


def exercise(binary, work):
    rows = list(cases())
    wire = work / "tokens.bin"
    with wire.open("wb") as stream:
        for token, decoded, _ in rows:
            for data in (token, decoded):
                stream.write(len(data).to_bytes(4, "little"))
                stream.write(data)
    lines = run(binary, wire, work=work).split(b"\n")
    if len(lines) != len(rows) + 1 or lines[-1]:
        raise AssertionError((binary, "wrong response count", len(lines)))
    for i, (token, _, expected) in enumerate(rows):
        if lines[i] != expected:
            raise AssertionError((binary, i, token[:80], expected[:80], lines[i][:80]))
    valid = sum(reply.startswith(b"ok ") for _, _, reply in rows)
    print(binary.name, valid, "valid,", len(rows) - valid, "rejected with code/offset", flush=True)


def check(compiler, work, local, gcc):
    module = "json" if local else "std/json"
    if local:
        shutil.copyfile(ROOT / "std/json.yv", work / "json.yv")
    else:
        (work / "std").mkdir()
        # Explicit std imports cannot silently pick up source tree copies.
        (work / "std/json.yv").write_bytes(b"must not be parsed\n")
        (work / "json.yv").write_bytes(b"must not be parsed\n")
    entry = work / "probe.yv"
    entry.write_bytes((HERE / entry.name).read_bytes().replace(b"use std/json", b"use " + module.encode()))
    report = json.loads(run(compiler, "check", entry, "--json", work=work))
    if report["diagnostics"] or len(report["sources"]) != (2 if local else 1):
        raise AssertionError(report)

    def reject(body, code):
        bad = work / "bad.yv"
        bad.write_text(f"use {module}\nfn main() {{\n{body}\n}}\n", encoding="utf-8")
        error = json.loads(run(compiler, "check", bad, "--json", rc=1, work=work))
        errors = [(Path(d["file"]).name, d["code"]) for d in error["diagnostics"]
                  if d["severity"] == "ERROR"]
        if errors != [(bad.name, code)]:
            raise AssertionError((body, error))

    reject("let _value = json.encodeString(42)", "E0001")
    reject("let _value = json.decodeString()", "E0012")
    reject('let _value = json.decodeStringBytes("bad")', "E0001")
    reject('let _value: String = json.decodeString("bad")', "E0001")
    reject('let input: Vec[byte] = [34,34]\nlet _s = json.decodeStringBytes(input) catch _ => String{}\nprintln(input.len())', "E0402")
    print("5 compile rejects passed", flush=True)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("json-" + mode + (".exe" if os.name == "nt" else ""))
        run(compiler, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)

    if gcc:
        c, binary = work / "probe.c", work / "json-asan-ubsan"
        run(compiler, "emit-c", entry, "-o", c, work=work)
        run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-DYV_ALLOC_CHECK",
            "-I", ROOT / "compiler/runtime", c, "-o", binary, work=work)
        symbols = run("nm", "-u", binary, work=work)
        if not all(marker in symbols for marker in (b"__asan_report_", b"__ubsan_handle_")):
            raise AssertionError("missing ASan or UBSan instrumentation")
        exercise(binary, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--local-module", action="store_true", help="bootstrap via ordinary local import")
    parser.add_argument("--sanitize-cc", help="also check generated C with Linux GCC and ASan/UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-json-") as temp:
        check(args.compiler.resolve(), Path(temp).resolve(), args.local_module, args.sanitize_cc)

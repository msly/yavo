"""Check byte-exact bounded file/pipe reads and the existing unbounded API."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = HERE / "probe.yv"
SUFFIX = ".exe" if os.name == "nt" else ""


def run(*args, work, data=b"", rc=0, output=b""):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    # input=bytes supplies an actual stdin pipe, including on empty input.
    result = subprocess.run(args, cwd=work, input=data, capture_output=True, timeout=300, env=env)
    stdout = result.stdout.replace(b"\r\n", b"\n") if os.name == "nt" else result.stdout
    if result.returncode != rc or result.stderr or (output is not None and stdout != output):
        raise AssertionError((result, rc, output))
    return stdout


def rejections(yavo, work):
    def reject(name, source, code="E0001", line=2):
        path = work / (name + ".yv")
        path.write_text(source + "\n", encoding="utf-8")
        report = json.loads(run(yavo, "check", path, "--json", work=work, rc=1, output=None))
        actual = [(Path(d["file"]).name, d["code"], d["line"])
                  for d in report["diagnostics"] if d["severity"] == "ERROR"]
        if actual != [(path.name, code, line)]:
            raise AssertionError((name, code, line, report))
        print(name, code, line)

    reject("pathType", """use std/fs
fn main() { let _ = fs.readBytesLimited(1, 8) catch _ { return } }""")
    reject("textLimit", """use std/fs
fn main() { let _ = fs.readTextLimited("f", true) catch _ { return } }""")
    reject("inputLimit", """use std/io
fn main() { let _ = io.readAllLimited("8") catch _ { return } }""")
    reject("fileError", """use std/fs
fn bad() -> String ! fs.Error { return try fs.readTextLimited("f", 1) }
fn main() {}""")
    reject("inputError", """use std/io
fn bad() -> String ! io.ReadError { return io.readAll() }
fn main() {}""")
    reject("otherModule", """use std/{fs, io}
fn bad() -> String ! fs.ReadError { return try io.readAllLimited(1) }
fn main() {}""")
    reject("unimported", "fn main() { let _ = io.readAllLimited(1) catch _ { return } }", "E0010", 1)


def cases():
    # Mode, input (None means absent file), byte limit and exact stdout status.
    raw = b"A\0B\r\n\x1a" + "雪".encode()
    block = b"x" * 65_535
    split = block + "雪".encode()
    for mode in ("bytes", "text", "stdin"):
        yield mode, b"", 0, "ok"
        yield mode, b"!", 0, "too-large"
        yield mode, raw, len(raw), "ok"
        yield mode, raw, len(raw) - 1, "too-large"
        yield mode, raw, (1 << 63) - 1, "ok"
        yield mode, raw, -1, "invalid-limit"
        yield mode, block, 65_536, "ok"
        yield mode, block + b"y", 65_536, "ok"
        yield mode, block + b"yz", 65_536, "too-large"
        yield mode, split, 65_536, "too-large"
        yield mode, split, len(split), "ok"
        yield mode, b"x" * 1_048_577, 1_048_576, "too-large"
        yield mode, b"\xffAB", 2, "too-large"  # length takes precedence over UTF-8
        yield mode, b"A\0\xff", 3, "ok" if mode == "bytes" else "utf8:2"
        yield "old-" + mode, split, 0, "ok"
    for mode in ("text", "bytes"):
        yield mode, None, 0, "io:true"
        yield mode, None, -1, "invalid-limit"
        yield "nul-" + mode, None, 4, "invalid-path"
        yield "nul-" + mode, None, -1, "invalid-limit"
    for mode in ("text", "stdin"):
        yield mode, block + b"\xe9\x9b", 65_537, "utf8:65535"
    yield "old-bytes", b"\0\xff\xfe", 0, "ok"
    yield "tail", raw, -1, "invalid-limit"
    yield "tail", raw, 0, "too-large"
    yield "tail", block + b"yz", 65_536, "too-large"
    # readLine may already hold part of the remaining stream in its own buffer.
    yield "line", raw, len(raw), "ok"
    yield "line", raw, 3, "too-large"
    yield "line", raw, -1, "invalid-limit"


def exercise(binary, work):
    for count, (mode, data, limit, status) in enumerate(cases(), 1):
        folder = work / f"{binary.stem}-{count}"
        folder.mkdir()
        path = folder / "测试 data.bin"
        stdin = b""
        pipe = mode in ("stdin", "old-stdin", "line", "tail")
        if pipe:
            stdin = (b"prefix\n" if mode == "line" else b"") + data
        elif data is not None:
            path.write_bytes(data)
        run(binary, mode, str(limit), path, work=folder, data=stdin,
            output=(status + "\n").encode())
        # A prefix must never be returned as success. Compare data as raw bytes
        # even on Windows: neither NUL, CRLF nor Ctrl-Z may be lost in transit.
        tail = mode in ("line", "tail") and status != "ok"
        expected = {"out.bin": data if status == "ok" else None,
                    "tail.bin": data[max(limit, 0):] if tail else None,
                    path.name: None if pipe else data}
        for name, want in expected.items():
            dest = folder / name
            actual = dest.read_bytes() if dest.exists() else None
            if actual != want:
                raise AssertionError((binary.name, count, mode, limit, status, name, "byte mismatch"))
    print(binary.name, count, "cases passed", flush=True)


def check(yavo, gcc, work):
    run(yavo, "check", SOURCE, work=work)
    # Old exhaustive matches must not acquire TooLarge or InvalidLimit.
    run(yavo, "check", ROOT / "selfhost/tests/errors51/driver.yv", work=work)
    rejections(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("bounded-" + mode + SUFFIX)
        run(yavo, "build", SOURCE, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "bounded.c", work / "bounded-asan-ubsan"
        run(yavo, "emit-c", SOURCE, "-o", c, work=work)
        run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime",
            c, "-o", binary, work=work)
        exercise(binary, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux: use GCC to run ASan and UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-bnd-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

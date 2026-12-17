"""Synthetic stdin, generated without invoking the application under test."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "golden.json"
TIMED = "large"


def mixed_tile():
    # Fixed 16-record block, in order: D I W E I X I E D X W E D I X E.
    # The label X marks intentionally malformed rows. No PRNG/library versions.
    rows = (
        b"DEBUG trace-id=03fe7a span=parser path=/api/query elapsed=1ms",
        b"INFO request id=143216 method=GET status=200 bytes=4012",
        b"WARN retry attempt=2 resource=db delay_ms=100",
        b"ERROR worker unavailable request=42 retry=false",
        "INFO 正常操作 count=5 bytes=5678".encode("utf-8"),
        b"info case-sensitive",
        b"INFO  leading blank in message",
        b"ERROR request id=7391 result=timeout retries=4",
        b"DEBUG lookup key=section-10 bytes=789 found=true",
        b"WARN\tmissing-space",
        b"WARN approaching quota actual=95 limit=100",
        b"ERROR sqlite disk full",
        b"DEBUG INFO nested level is part of the payload",
        b"INFO job=write elapsed=114976us user=synthetic",
        b"OTHER invalid",
        b"ERROR result=denied code=403 duration=0.11s peer=local",
    )
    return b"".join(row + (b"\r\n" if i % 3 == 0 else b"\n") for i, row in enumerate(rows))


def chunks(name):
    if name == TIMED:
        tile = mixed_tile() * 64
        for _ in range(1024):
            yield tile
        # An explicit long row makes peak RSS visible even for tiny static programs.
        yield b"WARN " + b"a" * (2**22 + 17) + b"\r\n"
        yield b"INFO final line without newline"
    elif name == "long":
        yield b"DEBUG " + b"x" * (2**20 + 3) + b"\n"
        yield b"J" * (2**20 + 9) + b"\nERROR last"
    elif name == "boundary":
        # CR at 4095; UTF-8 code point spans the next 64 KiB boundary.
        yield b"INFO " + b"z" * (4095 - 5) + b"\r\n"
        yield b"WARN " + b"x" * (65535 - 4097 - 5) + "🍎".encode("utf-8") + b"\n"
    else:
        yield {
            "empty": b"",
            "crlf": b"INFO ok\r\nWARN retry\r\nERROR end\r\n\r\nINFO \r\n",
            "unterminated": b"ERROR stop\nDEBUG last",
            "bare-cr": b"INFO \r",
            "blanks": b"\n\n\r\n",
            "grammar": (b" INFO bad\nINFO\tbad\nwarn bad\nERROR\nDEBUG \nINFOX x\n"
                        b"INFO  \nWARN \x00\nERROR good\nDEBUG " + "中文".encode() + b"\n"),
            "invalid": b"INFO valid\nWARN \xff\n",
            "truncated": b"DEBUG begin\nERROR \xf0\x9f",
            "strict-ok": b"INFO ok\nERROR valid",
            "strict-bad": b"INFO good\nBAD\nDEBUG a\n",
            "strict-invalid": b"BAD\nWARN \xff\n",
        }[name]


def manifest():
    return json.loads(GOLDEN.read_bytes())


def write_inputs(folder):
    for name, expected in manifest().items():
        if "sha256" not in expected:
            continue
        path = folder / name
        with path.open("xb") as f:
            for piece in chunks(name):
                f.write(piece)
        path.chmod(0o400)
    verify_inputs(folder)


def verify_inputs(folder):
    for name, expected in manifest().items():
        if "sha256" not in expected:
            continue
        path = folder / name
        with path.open("rb") as f:
            observed = hashlib.file_digest(f, "sha256").hexdigest()
        if observed != expected["sha256"] or path.stat().st_size != expected["bytes"]:
            raise ValueError(f"frozen input changed: {name}")


def compare(name, result, expected):
    actual = (result.returncode, result.stdout, result.stderr)
    want = (expected["exit"], expected["stdout"].encode(), expected["stderr"].encode())
    if actual != want:
        raise RuntimeError(f"wrong result for {name}: got {actual!r}, expected {want!r}")


def check(binary, folder):
    for name, expected in manifest().items():
        fd = os.open(folder if name == "io-directory" else folder / expected.get("input", name),
                     os.O_RDONLY)
        try:
            # A directory fd provokes a real Linux read error (EISDIR), not EOF.
            result = subprocess.run([binary, *expected["args"]], stdin=fd,
                                    capture_output=True, timeout=60)
        finally:
            os.close(fd)
        compare(name, result, expected)
    return len(manifest())

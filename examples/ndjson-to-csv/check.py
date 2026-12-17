"""Black-box checks for an already built ndjson-to-csv executable."""
import argparse
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile

USAGE = b"usage: ndjson-to-csv [--skip-invalid] --fields NAME[,NAME...] -\n"
READ, WRITE = b"error: read\n", b"error: write\n"
ONE = ("--fields", "x", "-")
SKIP = ("--skip-invalid", *ONE)


def expect(actual, expected, case):
    if actual != expected:
        def short(value):
            return [(len(v), v[:120]) if isinstance(v, bytes) else v for v in value]
        raise AssertionError((case, short(actual), short(expected)))


def cases():
    # No option parser outcome may depend on the contents of stdin.
    yield ("--help",), b"\xff", (0, USAGE, b"")
    for args in ((), ("-",), ("-h",), ("--skip-invalid",), ("--fields", "x"), ("--help", "-"),
                 ("--fields", "x", "input.txt"), (*ONE, "--skip-invalid"), ("--bad", *ONE),
                 *(("--fields", names, "-") for names in ("", ",x", "x,", "x,,y"))):
        yield args, b"\xff", (2, b"", USAGE)
    yield ONE, b"", (0, b"x\n", b"")
    yield ONE, b'{}\r\n{"x":""}\n{"x":null}', (0, b'x\n""\n""\nnull\n', b"")
    yield ONE, b'{"x":1,"\\u0078":2}', (0, b"x\n2\n", b"")
    yield ONE, b'{"x":"\\ud83d\\udcbb\\u0000"}', (0, "x\n💻\0\n".encode(), b"")
    yield ONE, b'{"x":"a,b\\"c\\r\\nd"}', (0, b'x\n"a,b""c\r\nd"\n', b"")
    yield ONE, b'{"x":"=1+2"}', (0, b"x\n=1+2\n", b"")
    yield ONE, b'{"x":-0.10E+023}', (0, b"x\n-0.10E+023\n", b"")
    yield ONE, b'{"x":  [1, {"a":true}]  }', (0, b'x\n"[1, {""a"":true}]"\n', b"")
    yield ("--fields", 'z,x,x,a.b,"', "-"), b'{"x":false,"a.b":42}', (
        0, b'z,x,x,a.b,""""\n,false,false,42,\n', b"")
    yield ("--fields", "雪, x", "-"), '{" x":1,"雪":"山"}'.encode(), (
        0, '雪, x\n山,1\n'.encode(), b"")
    # Reject invalid unselected members and invalid overwritten values too.
    for bad, offset in ((b"", 0), (b"   ", 3), (b"[]", 0), (b" false", 1),
                        (b'{"x":01}', 6), (b'{"x":}', 5), ('{"雪":}'.encode(), 7),
                        (b'{"x":3,"a":[1,]}', 14), (b'{"x":,"x":3}', 5),
                        (b'{"x":"\\uD800"}', 6), (b"{} []", 3), (b'{"x":', 5)):
        stream = b'{"x":7}\r\n' + bad + b'\n{"x":8}'
        yield ONE, stream, (3, b"x\n7\n", f"error: line 2 byte {offset}\n".encode())
        yield SKIP, stream, (0, b"x\n7\n8\n", b"skipped=1\n")
    yield SKIP, b'{"x":1}\n', (0, b"x\n1\n", b"")
    yield SKIP, b'\n[]\n{"x":2}\rx\n', (0, b"x\n", b"skipped=3\n")
    yield SKIP, b'{}\n[]\n\xff', (1, b'x\n""\n', READ)
    yield ONE, b'\xff', (1, b"x\n", READ)
    for depth in (63, 64):
        data = b'{"other":' + b"[" * depth + b"0" + b"]" * depth + b"}"
        yield ONE, data, ((0, b'x\n""\n', b"") if depth == 63
                          else (3, b"x\n", b"error: line 1 byte 72\n"))
    text = b"z" * (2 * 1024 * 1024)
    yield ONE, b'{"x":"' + text + b'"}', (0, b"x\n" + text + b"\n", b"")
    yield ONE, b'{"x":0}\n' * 100_000, (0, b"x\n" + b"0\n" * 100_000, b"")


def read_exact(stream, size):
    seen = b""
    while len(seen) < size:
        if not select.select([stream], [], [], 10)[0]:
            raise AssertionError("no complete CSV row before input EOF")
        chunk = stream.read(size - len(seen))
        if not chunk:
            break
        seen += chunk
    return seen


def late_epipe(binary):
    # The header succeeds; a consumer then closes its end before the first data row.
    with subprocess.Popen([binary, *ONE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, bufsize=0) as p:
        try:
            header = read_exact(p.stdout, 2)
            p.stdout.close()
            p.stdin.write(b'{"x":4}\n')
            p.stdin.close()
            p.wait(timeout=10)
            expect((p.returncode, header, p.stderr.read()), (1, b"x\n", WRITE), "late EPIPE")
        finally:
            if p.poll() is None:
                p.kill()


def live_pipe(binary):
    # Keep stdin open: two complete CSV lines must arrive *before* EOF.
    with subprocess.Popen([binary, *ONE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, bufsize=0) as p:
        try:
            p.stdin.write(b'{"x":4}\r\n')
            seen = read_exact(p.stdout, 4)
            out, err = p.communicate(b'{"x":5}', timeout=10)
            expect((p.returncode, seen, out, err), (0, b"x\n4\n", b"5\n", b""), "live pipe")
        finally:
            if p.poll() is None:
                p.kill()


def exercise(binary):
    for n, (args, data, expected) in enumerate(cases(), 1):
        p = subprocess.run([binary, *args], input=data, capture_output=True, timeout=120)
        expect((p.returncode, p.stdout, p.stderr), expected, (n, args))
    if os.name == "posix":
        live_pipe(binary)
        late_epipe(binary)
        n += 2
        rd, wr = os.pipe()
        os.close(rd)
        with os.fdopen(wr, "wb") as pipe:
            p = subprocess.run([binary, *ONE], input=b"", stdout=pipe,
                               stderr=subprocess.PIPE, timeout=10)
        expect((p.returncode, p.stderr), (1, WRITE), "EPIPE")
        n += 1
    if sys.platform == "linux":
        with tempfile.TemporaryDirectory() as directory:
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                p = subprocess.run([binary, *ONE], stdin=fd, capture_output=True, timeout=10)
            finally:
                os.close(fd)
        expect((p.returncode, p.stdout, p.stderr), (1, b"x\n", READ), "EISDIR")
        n += 1
        for args in (ONE, ("--help",)):
            with open("/dev/full", "wb") as full:
                p = subprocess.run([binary, *args], input=b"", stdout=full,
                                   stderr=subprocess.PIPE, timeout=10)
            expect((p.returncode, p.stderr), (1, WRITE), ("ENOSPC", args))
            n += 1
    print(f"{binary.name}: {n} cases passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    exercise(parser.parse_args().binary.resolve())

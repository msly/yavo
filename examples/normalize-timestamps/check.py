"""Run against an already-built executable. Python is test-only."""
import os
from pathlib import Path
import select
import subprocess as sp
import sys
from tempfile import TemporaryDirectory


exe = Path(sys.argv[1]).resolve(strict=True)
usage = b"usage: normalize-timestamps [--] [FILE|-]\n"
epoch = b"1970-01-01T00:00:00Z"
row = b"1970-01-01T00:00:00.000Z\n"
passed = 0


def expect(label, actual, expected):
    global passed
    if actual != expected:
        raise AssertionError(f"{label}: {repr(actual)[:320]} != {repr(expected)[:320]}")
    passed += 1


def run(label, data=b"", out=b"", status=0, error=b"", args=(), stdout=sp.PIPE):
    p = sp.run([exe, *args], cwd=root, input=data, stdout=stdout, stderr=sp.PIPE, timeout=10)
    expect(label, (p.returncode, p.stdout, p.stderr), (status, out, error))


with TemporaryDirectory(dir=Path.cwd()) as root:
    sample = (b"1970-01-01T00:59:59.999+01:00\r\n"
              b"2000-02-29T23:30:00.1-01:00\n2024-01-01T00:15:00.02+05:30")
    canonical = (b"1969-12-31T23:59:59.999Z\n"
                 b"2000-03-01T00:30:00.100Z\n2023-12-31T18:45:00.020Z\n")
    run("empty")
    run("default", sample, canonical)
    run("pipe", sample, canonical, args=["-"])
    run("idempotent", canonical, canonical)
    Path(root, "-").write_bytes(sample)
    run("escaped dash", out=canonical, args=["--", "-"])
    run("missing", status=1, error=b"error: read byte 0\n", args=["missing"])
    run("help", out=usage, args=["--help"])
    for args in [["-x"], ["-","-"], [""], ["--help", "file"]]:
        run(args, status=2, error=usage, args=args)

    # Place CR at the end of the first 64 KiB file read; LF starts the next.
    prefix = (epoch + b"\n") * 3115 + row * 4 + epoch + b"\r\n"
    if len(prefix) != 65537:
        raise AssertionError("bad split fixture")
    Path(root, "split input").write_bytes(prefix + b"1900-02-29T00:00:00Z\n")
    run("split CRLF", out=row * 3120, status=3, error=b"error: line 3121 byte 65545 date\n",
        args=["split input"])

    for bad, offset, code in [
        (b"\n", 0, "syntax"), (epoch + b"\r", 20, "syntax"),
        (epoch + b"\0\n", 20, "syntax"), (b"1970-\xff", 5, "utf8"),
        (b"1970-\xe2\x82", 5, "utf8"), (b"1" * 64, 4, "syntax"),
        (b"x" * 65, 64, "line-too-long"), (b"2016-12-31T23:59:60Z", 17, "leap-second"),
        (epoch[:-1] + b".0000Z", 23, "precision"), (epoch[:-1] + b"-00:00", 19, "unknown-offset"),
        (b"0001-01-01T00:00:00+00:01", 19, "range"),
    ]:
        err = f"error: line 2 byte {22 + offset} {code}\n".encode()
        run(bad, epoch + b"\r\n" + bad, row, 3, err)
    run("stop", epoch + b"\n\n" + epoch, row, 3, b"error: line 2 byte 21 syntax\n")

    if os.name == "posix":
        rd, wr = os.pipe()
        os.close(rd)
        with os.fdopen(wr, "wb") as broken:
            run("EPIPE", epoch + b"\n", None, 1, b"error: write\n", stdout=broken)
        # Leave the writer open: neither flush nor the length cap may wait for EOF.
        with sp.Popen([exe], cwd=root, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE) as p:
            try:
                p.stdin.write(epoch + b"\n1970")
                p.stdin.flush()
                if not select.select([p.stdout], [], [], 5)[0]:
                    raise AssertionError("no output before EOF")
                expect("pause", os.read(p.stdout.fileno(), 128), row)
                p.stdin.write(b"x" * 61)
                p.stdin.flush()
                expect("oversize before EOF", (p.wait(5), p.stdout.read(), p.stderr.read()),
                       (3, b"", b"error: line 2 byte 85 line-too-long\n"))
            finally:
                if p.poll() is None:
                    p.kill()
print(f"normalize-timestamps: {passed} checks passed ({os.name})")

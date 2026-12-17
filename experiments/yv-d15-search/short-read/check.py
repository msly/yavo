"""Linux: python3 check.py compiler/runtime before.c after.c (yv-search emit-c)."""
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

HIT = b"input:1:hit\n"
READ = b"error: read: input\n"


def cases():
    # A short read followed by EIO discards the unfinished block, not hits
    # from earlier blocks. A short read followed by EOF still yields data.
    yield "short-eof", b"hit\nabc", 1, "", (0, HIT, b"")
    yield "short-io", b"hit\nabc", 1, "E", (2, b"", READ)
    block = b"hit\n" + b"x" * 65531 + b"\n"
    yield "late-io", block + b"hit\nabc", 2, "E", (2, HIT, READ)
    yield "short-eintr", b"hit\nabc", 1, "I", (0, HIT, b"")
    yield "short-utf8", "hit雪\r\nhit".encode(), 1, "", (
        0, "input:1:hit雪\ninput:2:hit\n".encode(), b"")
    yield "split-utf8", b"x" * 65535 + "雪\r\nhit\n".encode(), 1, "", (
        0, b"input:2:hit\n", b"")
    yield "bad-utf8", b"hit\nabc\xff", 1, "", (2, HIT, b"error: utf8: input\n")
    # Legacy ordering: a NUL inside the same 64 KiB segment wins over
    # exceeding the line cap, even if the OS returned the excess first.
    yield "nul-after-limit", b"x" * (8 << 20) + b"abcd\0\n", 129, "", (
        2, b"", b"error: binary: input\n")


def check(source, runtime, tmp):
    exe = tmp / "probe"
    sp.run(["cc", "-std=c17", "-O0", "-I", runtime, source, Path(__file__).with_name("short.c"),
            "-Wl,--wrap=read", "-pthread", "-lm", "-o", exe], check=True)
    passed = 0
    for name, data, at, fault, expected in cases():
        (tmp / "input").write_bytes(data)
        for jobs in ("1", "4"):
            with tempfile.TemporaryFile(dir=tmp) as witness:
                fd = witness.fileno()
                env = dict(os.environ, YV_WITNESS=str(fd), YV_SHORT_AT=str(at), YV_NEXT=fault)
                result = sp.run([exe, "-j", jobs, "hit", "input"], capture_output=True,
                                cwd=tmp, env=env, pass_fds=(fd,), timeout=10)
                witness.seek(0)
                got = (result.returncode, result.stdout, result.stderr, witness.read())
                want = (*expected, ("S" + fault).encode())
                if got != want:
                    raise AssertionError((source, name, jobs, got, want))
                passed += 1
    print(f"{Path(source).name}: {passed} short-read checks passed", flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    with tempfile.TemporaryDirectory() as directory:
        for src in sys.argv[2:]:
            check(src, sys.argv[1], Path(directory))

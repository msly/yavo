"""Build the real CLI and compare its files, exit status and exact output."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = HERE / "main.yv"
SUFFIX = ".exe" if os.name == "nt" else ""
LIMIT = 1_048_576
MAX_ID = 9_223_372_036_854_775_807
USAGE = b"usage: migration-check MANIFEST APPLIED_ID\n"
INVALID_APPLIED = b"invalid applied migration ID\n"


def invoke(*args, cwd, expected=(0, b"", b"")):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    result = subprocess.run(args, cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL,
                            timeout=300, env=env)
    out, err = result.stdout, result.stderr
    if os.name == "nt":
        out, err = out.replace(b"\r\n", b"\n"), err.replace(b"\r\n", b"\n")
    actual = result.returncode, out, err
    if actual != expected:
        raise AssertionError((args, expected, actual))


def cases():
    # Input bytes, applied version, exit code, stdout, stderr.
    data = "0001\t建表\r\n003\tadd email index\r\n9\tarchive".encode()
    for applied, pending in (("0", 1), ("01", 3), ("2", 3), ("3", 9),
                             ("9", "none"), (str(MAX_ID), "none")):
        yield data, applied, 0, f"migrations=3 next={pending}\n".encode(), b""
    yield b"", "0", 0, b"migrations=0 next=none\n", b""
    yield f"{MAX_ID}\tlast\n".encode(), "0", 0, f"migrations=1 next={MAX_ID}\n".encode(), b""
    # A valid prefix is not a successful read: even one extra byte must fail.
    exact = b"1\t" + b"x" * (LIMIT - 2)
    too_large = b"manifest exceeds 1048576 bytes\n"
    snow = "雪".encode()
    yield exact, "0", 0, b"migrations=1 next=1\n", b""
    yield exact + b"x", "0", 2, b"", too_large
    yield exact[:-3] + snow, "0", 0, b"migrations=1 next=1\n", b""
    yield exact[:-2] + snow, "0", 2, b"", too_large
    yield exact[:-2] + snow[:2], "0", 3, b"", f"invalid UTF-8 at byte {LIMIT - 2}\n".encode()
    # Oversize takes precedence over invalid UTF-8 in either the prefix or the excess.
    yield b"\xff" + exact, "0", 2, b"", too_large
    yield exact + b"\xff", "0", 2, b"", too_large
    yield b"1\ta\n003\tb\n3\tc\n4\td\n4\te\n", "0", 1, b"", b"duplicate migration 3\n"
    yield b"4\ta\n4\tb\n3\tc\n", "0", 1, b"", b"line 3: migration 3 follows 4 out of order\n"
    yield b"9\ta\n1\tb\n9\tc\n", "9", 1, b"", b"line 2: migration 1 follows 9 out of order\n"
    for bad in (b"", b"0\tx", b"-1\tx", b"+1\tx", b"1 x", b"1\t", b"1\t   ",
                b"1\tx\ty", b"1\tx\ry", b"1\tx\x00", b"1\tx\x7f", b"1.5\tx",
                b"9223372036854775808\tx", b"\xef\xbb\xbf1\tx"):
        # Even a preceding inversion must not hide a malformed suffix.
        yield b"9\ta\n1\tb\n" + bad + b"\n", "0", 2, b"", (
            b"line 3: expected positive ID, tab and migration name\n")
    yield b"x\n1\t\xff", "0", 3, b"", b"invalid UTF-8 at byte 4\n"
    # A multi-byte character straddling the runtime's 64 KiB read buffer.
    boundary = b"1\t" + b"x" * (65_535 - 2)
    yield boundary + "雪".encode(), "0", 0, b"migrations=1 next=1\n", b""
    yield boundary + b"\xe9\x9b", "0", 3, b"", b"invalid UTF-8 at byte 65535\n"


def exercise(binary, work):
    path = work / "测试 manifest.tsv"
    missing = work / "missing.tsv"
    invoke(binary, cwd=work, expected=(2, b"", USAGE))
    invoke(binary, missing, "0", "extra", cwd=work, expected=(2, b"", USAGE))
    invoke(binary, missing, "0", cwd=work, expected=(3, b"", b"cannot read migration manifest\n"))
    invalid = ("-1", "+1", str(MAX_ID + 1), "1.5", " 2")
    for applied in invalid:
        invoke(binary, missing, applied, cwd=work, expected=(2, b"", INVALID_APPLIED))
    if missing.exists():
        raise AssertionError("missing file was created")
    count = len(invalid) + 3
    for data, applied, code, out, err in cases():
        path.write_bytes(data)
        try:
            invoke(binary, path, applied, cwd=work, expected=(code, out, err))
        except AssertionError as error:
            raise AssertionError((count + 1, data[:64], str(error))) from error
        if path.read_bytes() != data:
            raise AssertionError("manifest was modified")
        count += 1
    print(binary.name, count, "cases passed", flush=True)


def check(yavo, gcc, work):
    invoke(yavo, "check", SOURCE, cwd=work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("migration-check-" + mode + SUFFIX)
        invoke(yavo, "build", SOURCE, "-o", binary, *flags, cwd=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "migration.c", work / "migration-check-asan-ubsan"
        invoke(yavo, "emit-c", SOURCE, "-o", c, cwd=work)
        invoke(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
               "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime",
               c, "-o", binary, cwd=work)
        exercise(binary, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux: use GCC for ASan and UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-mig-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

"""Independent executable oracle for the Yavo Base64 tool; Linux tests only."""
import argparse
import base64
import binascii
from collections import Counter
from hashlib import sha256, shake_256
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
D14 = HERE.parents[1] / "yv-d14-stream/verify/streams.py"
PIN = "5a0af3e25a061136f4d52e49872d883b62ce94f7320bf00c45155c57b850da56"
if sha256(D14.read_bytes()).hexdigest() != PIN:
    raise SystemExit("D14 pipe fixture changed")
helpers = runpy.run_path(str(D14))
sha, check, child, fragment, read_exact = (helpers[k] for k in ("sha", "check", "child", "fragment", "read_exact"))

USAGE = b"usage: yavo-base64 (encode|decode) [--url-safe] [--no-padding] [--] FILE\n"
WRITE = (1, None, b"error: write\n")
BLOCK = 65536
URL, RAW = "--url-safe", "--no-padding"
MODES = [(), (URL,), (RAW,), (URL, RAW)]
# RFC 4648 section 10; last two rows additionally distinguish the alphabets.
VECTORS = [
    (b"", b""), (b"f", b"Zg=="), (b"fo", b"Zm8="), (b"foo", b"Zm9v"),
    (b"foob", b"Zm9vYg=="), (b"fooba", b"Zm9vYmE="), (b"foobar", b"Zm9vYmFy"),
    (b"\xfb\xff", b"+/8="), (b"\xff\xff\xff\x00", b"////AA=="),
]


def encode(raw, mode):
    coder = base64.urlsafe_b64encode if URL in mode else base64.b64encode
    data = coder(raw)
    return data.rstrip(b"=") if RAW in mode else data


def canonical(data, mode):
    # validate=True alone accepts e.g. Zh==. Re-encoding independently
    # enforces the exact alphabet, pad count and zero unused tail bits.
    adjusted = data + b"=" * (-len(data) % 4) if RAW in mode else data
    try:
        raw = base64.b64decode(adjusted, altchars=b"-_" if URL in mode else None, validate=True)
    except binascii.Error:
        return None
    return raw if encode(raw, mode) == data else None


def positives(mode):
    for i, (raw, std) in enumerate(VECTORS):
        ref = std.replace(b"+", b"-").replace(b"/", b"_") if URL in mode else std
        if RAW in mode:
            ref = ref.rstrip(b"=")
        check(("RFC", i), encode(raw, mode), ref)
        yield f"vector-{i}", raw
    yield "all-octets", bytes(range(256))
    # Fixed pseudo-random bytes with both kinds of quantum/block remainder.
    for size in (17, 63, 49151, 49152, 49153, BLOCK-1, BLOCK, BLOCK+1, 2*BLOCK+2):
        yield f"shake-{size}", shake_256(b"YV-D16").digest(size)


def negatives(mode):
    # Manually specified first errors, relative to a known good prefix.
    yield b"A", 1, "invalid-length"
    for x in (b" ", b"\n", b"\r", b"\t", b"\x00", b"\x80", b"\xff", b"!",
              *([b"+", b"/"] if URL in mode else [b"-", b"_"])):
        yield b"Zg" + x, 2, "invalid-byte"
    yield b"=", 0, "invalid-padding"
    yield b"A=", 1, "invalid-padding"
    if RAW in mode:
        yield b"Zg==", 2, "invalid-padding"
        yield b"Zm8=", 3, "invalid-padding"
    else:
        yield b"Zg", 2, "missing-padding"
        yield b"Zm8", 3, "missing-padding"
        yield b"Zg=", 3, "missing-padding"
        yield b"Zg=x", 3, "invalid-padding"
        yield b"Zg=\xff", 3, "invalid-padding"
    # Every nonzero low nibble / pair of bits, with and without '='.
    for c in b"hijklmnopqrstuv":
        yield b"Z" + bytes([c]) + (b"" if RAW in mode else b"=="), 1, "noncanonical-tail"
    for c in b"9" + (b"-_" if URL in mode else b"+/"):
        yield b"Zm" + bytes([c]) + (b"" if RAW in mode else b"="), 2, "noncanonical-tail"


def samples():
    for flags in MODES:
        for key, raw in positives(flags):
            data = encode(raw, flags)
            check(("reference", key), canonical(data, flags), raw)
            yield key, ("encode", *flags), raw, (0, data, b"")
            yield key, ("decode", *flags), data, (0, raw, b"")
        # Offset 65536 is the first byte after a full block. Larger prefixes
        # also test that a later input error doesn't silently discard output.
        for n, (bad, offset, code) in enumerate(negatives(flags)):
            prefix = b"\xfb\xff\x00" * (BLOCK // 4 if n % 3 == 0 else 1)
            good = encode(prefix, flags)
            check(("reject", bad), canonical(good + bad, flags), None)
            err = f"error: byte {len(good) + offset} {code}\n".encode()
            yield f"reject-{n}", ("decode", *flags), good + bad, (3, prefix, err)
        if RAW not in flags:
            for extra in (b"=", b"\xff", b"\n", b"AAAA"):
                data = b"A" * (BLOCK - 4) + b"Zg=="
                raw = canonical(data, flags)
                check("reject-after-pad", canonical(data + extra, flags), None)
                yield f"trailing-{extra.hex()}", ("decode", *flags), data + extra, (
                    3, raw, b"error: byte 65536 trailing-data\n")


def suite(binary, wd, limited):
    records = []

    def verify(name, argv, data, got, want, **details):
        for what, actual, expected in zip(("exit", "stdout", "stderr"), got, want, strict=True):
            check((name, argv, what), actual, expected)
        status, out, err = got
        records.append(dict(case=name, argv=argv, input=sha(data), exit=status,
                            output=sha(out) if out is not None else None, error=err.decode(), **details))

    def run(name, argv, data, expected, *, source=None, sink=sp.PIPE):
        opts = dict(input=data) if source is None else dict(stdin=source)
        p = sp.run([binary, *argv], cwd=wd, stdout=sink, stderr=sp.PIPE, timeout=15, **opts)
        verify(name, argv, data, (p.returncode, p.stdout, p.stderr), expected)

    for name, opts, data, expected in samples():
        run("stdin/" + name, (*opts, "-"), data, expected)
        (wd / "bin file").write_bytes(data)
        run("file/" + name, (*opts, "bin file"), data, expected, source=sp.DEVNULL)

    for flag in ("-h", "--help"):
        run("usage/help", (flag,), b"", (0, USAGE, b""))
    for args in [(), ("no", "-"), ("encode",), (URL, "encode", "-"), ("decode", "x", "y"),
                 ("decode", URL, URL, "-"), ("encode", RAW, RAW, "-"), ("encode", "--",),
                 ("encode", "--bad", "-"), ("encode", "-h"), ("encode", ""), ("decode", "-", RAW)]:
        run("usage/bad", args, b"", (2, b"", USAGE.strip() + b"\n"))
    for verb, src, dst in [("encode", b"\xfb\xff", b"-_8"), ("decode", b"-_8", b"\xfb\xff")]:
        for path in ("-", "--url-safe"):
            (wd / path).write_bytes(src)
            run("usage/literal", (verb, RAW, URL, "--", path), src, (0, dst, b""), source=sp.DEVNULL)

    def chunks(name, argv, pieces, want, early=False):
        # fragment() waits until the kernel pipe is drained before each
        # subsequent write; an ordinary sequence of writes can coalesce.
        with child([binary, *argv], wd) as p:
            for i, data in enumerate(pieces):
                fragment(p, data, final_exit=want[0] if early and i + 1 == len(pieces) else None)
            if early:  # definitive error, producer hasn't closed
                got = p.wait(timeout=10), p.stdout.read(), p.stderr.read()
            else:
                out, err = p.communicate(timeout=10)
                got = p.returncode, out, err
            verify(name, argv, b"".join(pieces), got, want, cuts=list(map(len, pieces)))

    for mode in MODES:
        for raw in (b"\xfb\xff\x00fooA", b"\xfb\xff\x00fooAB"):
            encoded = encode(raw, mode)
            for action, data, output in (("encode", raw, encoded), ("decode", encoded, raw)):
                args = (action, *mode, "-")
                for i in range(1, len(data)):
                    chunks("split/every-cut", args, [data[:i], data[i:]], (0, output, b""))
                pieces = [data[i:i+1] for i in range(len(data))]
                chunks("split/octet", args, pieces, (0, output, b""))
        # Vary read lengths independently of the implementation. Keep all
        # output below PIPE_BUF, since a paused producer isn't draining yet.
        raw = shake_256(b"fragmented").digest(3011)
        encoded = encode(raw, mode)
        for action, data, output in (("encode", raw, encoded), ("decode", encoded, raw)):
            pos, pieces = 0, []
            for width in shake_256(b"YV-D16-widths").digest(len(data)):
                pieces.append(data[pos:pos+1+width])
                pos += 1 + width
                if pos >= len(data):
                    break
            chunks("split/variable", (action, *mode, "-"), pieces, (0, output, b""))
    for tail, reason, offset, out in [
            (b"Zg=!", "invalid-padding", 7, b"foo"), (b"Zh==", "noncanonical-tail", 5, b"foo"),
            (b"Zg==!", "trailing-data", 8, b"foof"), (b"Zg\x00", "invalid-byte", 6, b"foo")]:
        chunks("split/early", ("decode", "-"), [b"Zm9v", *(bytes([b]) for b in tail)],
               (3, out, f"error: byte {offset} {reason}\n".encode()), early=True)

    for verb, quantum, out, pending in [
            ("encode", b"\xff\x00\xfe", b"/wD+", b"ab"), ("decode", b"/wD+", b"\xff\x00\xfe", b"Zg=")]:
        args = (verb, "-")
        data = quantum + pending
        with child([binary, *args], wd) as p:
            fragment(p, data)
            read_exact("paused", p, out)
            check("premature exit", p.poll(), None)
            last, want = (b"c", b"YWJj") if verb == "encode" else (b"=", b"f")
            tail, err = p.communicate(last, timeout=10)
            verify("split/paused", args, data + last, (p.returncode, out + tail, err), (0, out + want, b""))
        with child([binary, *args], wd) as p:
            fragment(p, quantum)
            read_exact("EPIPE", p, out)
            p.stdout.close()
            fragment(p, quantum, final_exit=1)
            verify("io/EPIPE", args, quantum * 2, (p.wait(timeout=10), out, p.stderr.read()),
                   (1, out, WRITE[2]))
        rd, wr = os.pipe()
        with os.fdopen(rd, "rb") as src, os.fdopen(wr, "wb", buffering=0) as writer:
            os.set_blocking(rd, False)
            writer.write(data)  # EAGAIN after a valid quantum and an uncommitted tail
            run("io/EAGAIN", args, data, (1, out, f"error: read byte {len(data)}\n".encode()), source=src)
        run("io/open-failure", (verb, "missing"), b"", (1, b"", b"error: read byte 0\n"))
        fd = os.open(wd, os.O_DIRECTORY | os.O_RDONLY)
        try:
            run("io/EISDIR", args, b"", (1, b"", b"error: read byte 0\n"), source=fd)
        finally:
            os.close(fd)
    with open("/dev/full", "wb") as full:
        for verb, data in [("encode", b"\x00"), ("decode", b"AA=="), ("decode", b"AA==x")]:
            run("io/ENOSPC", (verb, "-"), data, WRITE, sink=full)
        run("io/help-write", ("--help",), b"", WRITE, sink=full)

    # A real kernel pipe links the two native tools. Limit each child well
    # below the stream length outside ASan (which reserves huge virtual ranges).
    limit = 12 << 20
    prefix = ["prlimit", f"--as={limit}", "--"] if limited else []
    src = shake_256(b"YV-D16-pipe").digest((16 << 20) + 1)
    (wd / "raw").write_bytes(src)
    for mode in [(), (URL, RAW)]:
        up, down = ("encode", *mode, "raw"), ("decode", *mode, "-")
        with child([*prefix, binary, *up], wd) as a, child([*prefix, binary, *down], wd, source=a.stdout) as b:
            a.stdout.close()
            raw, err = b.communicate(timeout=90)
            check("encoder exit", a.wait(timeout=10), 0)
            check("encoder stderr", a.stderr.read(), b"")
            verify("pipe/round-trip", down, src, (b.returncode, raw, err), (0, src, b""),
                   bytes=len(src), encoder=up, as_limit=limit if limited else None)
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--limited", action="store_true", help="cap both pipeline children; not for ASan")
    args = parser.parse_args()
    binary = args.binary.resolve()
    before = sha(binary.read_bytes())
    if args.output.exists():
        raise SystemExit("refusing to overwrite existing evidence")
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as tmp:
        if shutil.disk_usage(tmp).free < 3_000_000_000 + (64 << 20):
            raise SystemExit("insufficient scratch space")
        results = suite(binary, Path(tmp), args.limited)
    check("binary changed", sha(binary.read_bytes()), before)
    counts = Counter(r["case"].split("/")[0] for r in results)
    with args.output.open("x") as f:
        json.dump(dict(executable=before, verifier=sha(Path(__file__).read_bytes()), pipe_fixture=PIN,
                       python=sys.version, groups=counts, total=len(results), cases=results,
                       sanitizer={k: os.getenv(k) for k in ("ASAN_OPTIONS", "UBSAN_OPTIONS")}), f, indent=2)
        f.write("\n")
    print(len(results), dict(counts))

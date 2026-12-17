"""D17 Linux differential oracle; tests native CLI processes, never linked into Yavo."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256, shake_256
import json
import os
from pathlib import Path
import re
import runpy
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "yv-d16-base64"
DRIVER = OLD / "verify/check.py"
WITNESS = OLD / "qualification/oracle-release.json"
PIN = "156f0e83b26a60d5c235cbc2e162510df27b4445579217b5960b5e464987e45f"
PIN16 = "68de8782ca1a5a1130fa25cb03e256c08b9f7b315100a840c2c924d93acd25a2"
if sha256(DRIVER.read_bytes()).hexdigest() != PIN or sha256(WITNESS.read_bytes()).hexdigest() != PIN16:
    raise SystemExit("D16 reference changed")
old = runpy.run_path(str(DRIVER))
sha, check, child, fragment, read_exact, canonical, encode = (
    old[k] for k in ("sha", "check", "child", "fragment", "read_exact", "canonical", "encode"))
URL, RAW = old["URL"], old["RAW"]
MODES = old["MODES"]


def expected(data, mode):
    """The D16 Python standard-library oracle decides canonicality. For rejects,
    extract whole groups by regex; inspect just the first exceptional group."""
    raw = canonical(data, mode)
    if raw is not None:
        return 0, raw, b""
    digit = rb"[A-Za-z0-9_-]" if URL in mode else rb"[A-Za-z0-9+/]"
    end = re.match(rb"(?:" + digit + rb"{4})*", data).end()
    plain = canonical(data[:end], mode)
    tail = data[end:end + 4]

    def reject(n, code, keep=b""):
        return 3, plain + keep, f"error: byte {end+n} {code}\n".encode()

    n = re.match(digit + rb"*", tail).end()
    if n == len(tail):
        if n == 1:
            return reject(n, "invalid-length")
        if RAW not in mode:
            return reject(n, "missing-padding")
        return reject(n - 1, "noncanonical-tail")
    if tail[n] != ord("="):
        return reject(n, "invalid-byte")
    if RAW in mode or n < 2:
        return reject(n, "invalid-padding")
    if len(tail) < 4:
        return reject(3, "missing-padding")
    if n == 2 and tail[-1:] != b"=":
        return reject(3, "invalid-padding")
    last = canonical(tail, mode)
    if last is None:
        return reject(n - 1, "noncanonical-tail")
    return reject(4, "trailing-data", last)


def cases(mode):
    prefix = encode(shake_256(b"D17-prologue").digest(57), mode)
    suffix = b"AgME" * 17
    # Every possible byte in each position after multiple complete quanta.
    # The suffix must be ignored on error, even if it's otherwise all valid.
    for i in range(4):
        for value in range(256):
            unit = b"A" * i + bytes([value]) + b"A" * (3 - i)
            yield f"lane/{i}/{value}", prefix + unit + suffix, "stdin", None
    for i in range(128):
        seed = shake_256(b"D17-fault" + bytes([i])).digest(1028)
        buf = bytearray(encode(seed[4:5 + seed[0] * 4], mode))
        for j in (1, 2, 3):
            loc = (seed[j] * 257 + seed[j+3]) % len(buf)
            buf[loc] = (seed[j+6], ord("="), seed[j+9] & 127)[j-1]
        yield f"mutate/{i}", prefix + buf, "stdin", None
    # Real regular files: changes on both sides of the first two 64KiB cuts.
    for block in (65536, 131072):
        stream = encode(b"\xfb\xff\0" * (block // 4 + 4), mode)
        for pos in range(block - 5, block + 6):
            for val in (0, 255, ord("=")):
                faulty = stream[:pos] + bytes([val]) + stream[pos+1:]
                yield f"boundary/{pos}/{val}", faulty, "file", None
        for start in (block-4, block):
            for tail in (b"A", b"AA", b"AB", b"AA=", b"AB=", b"AA=a", b"AA==",
                         b"AA==!", b"AB==", b"AAA", b"AAB", b"AAB=", b"AAA=!", b"AAA="):
                yield f"tail/{start}/{tail.hex()}", stream[:start] + tail, "file", None
    # Force 0/1/2/3 pending digits before a long second fragment. Read the
    # validated prefix before writing again, rather than relying on timing.
    for carry in range(4):
        first = prefix + b"A" * carry
        for tail in (b"AA==", b"AB==", b"AAA", b"AAB", b"AA=!", b"!AA=", b"AAA=!", b""):
            more = b"A" * (-carry % 4) + suffix + tail
            yield f"pause/{carry}/{tail.hex()}", first + more, "pause", len(first)


def exercise(binary, work):
    for mode in MODES:
        for key, data, src, cut in cases(mode):
            want = expected(data, mode)
            path = work / "case.bin"
            argv = [binary, "decode", *mode, path if src == "file" else "-"]
            if src == "pause":
                with child(argv, work) as p:
                    fragment(p, data[:cut])
                    head = canonical(data[:cut // 4 * 4], mode)
                    read_exact(key, p, head)
                    check((key, mode, "early exit"), p.poll(), None)
                    tail, err = p.communicate(data[cut:], timeout=10)
                    out = head + tail
            else:
                if src == "file":
                    path.write_bytes(data)
                opts = dict(stdin=sp.DEVNULL) if src == "file" else dict(input=data)
                p = sp.run(argv, cwd=work, capture_output=True, timeout=10, **opts)
                out, err = p.stdout, p.stderr
            for part, got, ref in zip(("rc", "stdout", "stderr"), (p.returncode, out, err), want, strict=True):
                check((key, mode, part), got, ref)
            yield [list(mode), key, src, cut, sha(data), p.returncode, sha(out), err.decode()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path, help="new .json.gz, also writes small summary adjacent")
    parser.add_argument("--against", type=Path, help="compare every case to a baseline .json.gz")
    args = parser.parse_args()
    binary = args.binary.resolve()
    digest = sha(binary.read_bytes())
    receipt = Path(str(args.output) + ".summary.json")
    if receipt.exists() or args.output.exists():
        raise SystemExit("refusing to replace evidence")
    stat = os.statvfs(args.output.parent)
    if stat.f_bavail * stat.f_frsize < 3_000_000_000 + (16 << 20) or stat.f_favail < 150010:
        raise SystemExit("insufficient space")
    # Cross-check offset/precedence oracle against all archived D16 decode samples.
    samples = [x for x in old["samples"]() if x[1][0] == "decode"]
    for key, opts, data, want in samples:
        check(("archived", key, opts), expected(data, opts[1:]), want)
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as tmp:
        rows = list(exercise(binary, Path(tmp)))
    check("binary changed", sha(binary.read_bytes()), digest)
    if args.against:
        with gzip.open(args.against, "rt") as f:
            baseline = json.load(f)
        for i, (a, b) in enumerate(zip(rows, baseline, strict=True)):
            check(("differential", i), a, b)
    blob = json.dumps(rows, separators=(",", ":")).encode()
    with args.output.open("xb") as f:
        f.write(gzip.compress(blob, mtime=0))
    summary = dict(binary=digest, script=sha(Path(__file__).read_bytes()), d16_oracle=PIN,
                   d16_release_witness=PIN16, archive_checks=len(samples),
                   against_gzip=sha(args.against.read_bytes()) if args.against else None,
                   total=len(rows), by_kind=Counter(r[1].split("/")[0] for r in rows),
                   outcomes=Counter(r[-1].strip().split(" ")[-1] or "OK" for r in rows),
                   sources=Counter(r[2] for r in rows), modes=Counter(" ".join(r[0]) or "default" for r in rows),
                   rows_sha256=sha(blob), gzip_sha256=sha(args.output.read_bytes()))
    with receipt.open("x") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()

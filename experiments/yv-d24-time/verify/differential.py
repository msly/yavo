"""Independent test-only RFC3339 subset oracle (Python 3.9+).

From the repository root with std/rfc3339 embedded:
  P=experiments/yv-d24-time/verify
  "$YAVO" build "$P/probe.yv" --release -o "$SCRATCH/time-probe"
  python3 -B "$P/differential.py" "$SCRATCH/time-probe"

No argument generates the Python manifest only, not a pass. P parses RFC3339
and F formats integer milliseconds. Every success compares both the exact
epoch value and UTC bytes, and the probe requires a round trip. For errors
the oracle checks rejection and probe checks nonempty codes and bounded byte
positions; exact diagnostic codes and positions belong to the native suite.
No local timezone, clock lookup, float timestamps or on-disk test vectors.
"""
import argparse
from calendar import monthrange
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256, shake_256
import json
from pathlib import Path
import re
import subprocess

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MILLI = timedelta(milliseconds=1)
FIRST = (datetime.min.replace(tzinfo=timezone.utc) - EPOCH) // MILLI
LAST = (datetime.max.replace(tzinfo=timezone.utc) - EPOCH) // MILLI
STAMP = re.compile(
    r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d{1,3}))?"
    r"(Z|[+-]\d\d:\d\d)", re.ASCII)


def parse(text):
    # datetime's permissive ISO parser cannot decide our lexical contract.
    m = STAMP.fullmatch(text)
    if m is None or m[8] == "-00:00":
        raise ValueError("syntax or unknown offset")
    minutes = 0
    if m[8] != "Z":
        hour, minute = map(int, m[8][1:].split(":"))
        if hour >= 24 or minute >= 60:
            raise ValueError("offset")
        minutes = (hour * 60 + minute) * (-1 if m[8][0] == "-" else 1)
    zone = timezone(timedelta(minutes=minutes))
    micros = int((m[7] or "").ljust(6, "0"))
    local = datetime(*map(int, m.groups()[:6]), micros, tzinfo=zone)
    return local.astimezone(timezone.utc)


def expect(op, text):
    try:
        utc = parse(text) if op == "P" else EPOCH + int(text) * MILLI
    except (ValueError, OverflowError):
        return "error"
    millis = (utc - EPOCH) // MILLI
    return f"{millis} " + utc.isoformat(timespec="milliseconds").removesuffix("+00:00") + "Z"


def offset(minutes):
    h, m = divmod(abs(minutes), 60)
    return ("-" if minutes < 0 else "+") + f"{h:02d}:{m:02d}"


def cases():
    # Extremal signed int, date range, negative remainders, civil and integer rollovers.
    for ms in (-(1 << 63), (1 << 63) - 1):
        yield "F", str(ms)
    for base in [FIRST, LAST, 0, -1000, 1000, -86400000, 86400000,
                 -(1 << 31) * 1000, (1 << 31) * 1000]:
        for delta in (-1000, -999, -1, 0, 1, 999, 1000):
            yield "F", str(base + delta)
    for prefix in ("0000-12-31", "0001-01-01", "9999-12-31", "10000-01-01"):
        for clock in ("00:00:00", "00:00:59.999", "00:01:00", "23:58:59.999",
                      "23:59:00", "23:59:59.999"):
            for zone in ("Z", "+00:00", "+00:01", "-00:01", "+23:59", "-23:59"):
                yield "P", f"{prefix}T{clock}{zone}"

    # Leap membership for every year; both sides of every month boundary
    # over a complete Gregorian 400-year cycle, including the year 1582.
    for year in range(1, 10000):
        yield "P", f"{year:04d}-02-28T23:59:59.999-00:01"
        yield "P", f"{year:04d}-02-29T00:00:00+23:59"
    for year in range(1501, 1901):
        for month in range(1, 13):
            day = monthrange(year, month)[1]
            for d in (day, day + 1):
                yield "P", f"{year:04d}-{month:02d}-{d:02d}T23:59:59.9-12:34"
    for minutes in range(-1439, 1440):
        yield "P", "2000-03-01T00:00:00.01" + offset(minutes)
    for width in (1, 2, 3):
        for digits in range(10 ** width):
            yield "P", f"1969-12-31T23:59:59.{digits:0{width}d}Z"

    for suffix in ("", "z", "Z ", "Z\n", ".Z", ".0000Z", ".1234Z", ".000000000Z",
                   ".123456789Z", ".1e2Z", ",1Z", ".1", "+00", "+0000", "-00:00",
                   "+24:00", "-00:60", "+01:99", "-99:99", "." + "1" * 4096 + "Z"):
        yield "P", "2024-01-01T00:00:00" + suffix
    for text in ("2024-00-01", "2024-13-01", "2024-02-00"):
        yield "P", text + "T00:00:00Z"
    for clock in ("24:00:00", "23:60:00", "23:59:60", "23:59:61", "23:59:60.0"):
        yield "P", "2016-12-31T" + clock + "Z"
    for sample in ("2024-03-01T00:00:00Z", "2000-02-29T21:12:34.567-08:15"):
        for i in range(len(sample)):
            yield "P", sample[:i]
            for c in ("\0", "\n", " ", "t", "３", "雪", "1", "9"):
                yield "P", sample[:i] + c + sample[i + 1:]
        for c in ("\ufeff", "\t", "\r", "\0", "Z", "🐋"):
            yield "P", c + sample
            yield "P", sample + c

    # Stable distributed dates independent of Python's random implementation.
    entropy = shake_256(b"yv-d24 datetime differential").digest(8192 * 10)
    for i in range(0, len(entropy), 10):
        ms = FIRST + int.from_bytes(entropy[i:i+8], "big") % (LAST - FIRST + 1)
        yield "F", str(ms)
        zone = int.from_bytes(entropy[i+8:i+10], "big") % 2879 - 1439
        civil = (EPOCH + ms * MILLI).replace(tzinfo=None)
        yield "P", civil.isoformat(timespec="milliseconds") + offset(zone)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("binary", nargs="?", type=Path, help="omit to print oracle manifest only")
    args = cli.parse_args()
    wire, expected = bytearray(), bytearray()
    counts = Counter()
    for op, text in cases():
        value = expect(op, text)
        counts[op + ("/reject" if value == "error" else "/roundtrip")] += 1
        wire.extend((op + json.dumps(text, ensure_ascii=True) + "\n").encode("ascii"))
        expected.extend((value + "\n").encode("ascii"))
    lock = dict(cases=sum(counts.values()), breakdown=dict(sorted(counts.items())),
                input_sha256=sha256(wire).hexdigest(), expected_sha256=sha256(expected).hexdigest())
    if not args.binary:
        print(json.dumps(lock, indent=2))
        return
    if lock != json.loads(Path(__file__).with_name("golden.json").read_text()):
        raise SystemExit("datetime corpus or oracle changed")
    exe = args.binary.resolve(strict=True)
    digest = sha256(exe.read_bytes()).hexdigest()
    proc = subprocess.run([exe], input=bytes(wire), capture_output=True, timeout=90)
    if proc.returncode or proc.stderr:
        raise SystemExit(f"probe exited {proc.returncode}: {proc.stderr[:500]!r}")
    if proc.stdout != expected:
        want, got = expected.split(b"\n"), proc.stdout.split(b"\n")
        for i, (a, b) in enumerate(zip(want, got)):
            if a != b:
                case = wire.split(b"\n")[i]
                raise SystemExit(f"case {i} {case[:95]!r}: expected {a!r}, got {b[:140]!r}")
        raise SystemExit(f"record count mismatch: expected {len(want)-1}, got {len(got)-1}")
    if digest != sha256(exe.read_bytes()).hexdigest():
        raise SystemExit("probe changed during run")
    print(json.dumps(dict(**lock, passed=lock["cases"], binary_sha256=digest,
                          stdout_sha256=sha256(proc.stdout).hexdigest()), indent=2))


if __name__ == "__main__":
    main()

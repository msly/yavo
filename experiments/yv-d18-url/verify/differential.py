"""Offline, independent std/url oracle. Test-only Python 3.11+."""
from collections import Counter
from hashlib import sha256, shake_256
from pathlib import Path
import argparse
import json
import re
import subprocess
from urllib.parse import parse_qsl, quote, quote_plus, unquote_to_bytes

HERE = Path(__file__).resolve().parent
HEX = rb"[0-9a-fA-F]{2}"
MALFORMED = re.compile(rb"%(?!"+HEX+rb")")
TOKEN = re.compile(rb"%"+HEX+rb"|.", re.S)


def path(text):
    return quote(text, safe="")


def form(text):
    # quote_plus always preserves '~'; the form contract preserves '*' instead.
    return quote_plus(text, safe="*").replace("~", "%7E")


class Bad(Exception):
    pass


def decode(src, form_mode, base=0):
    bad = MALFORMED.search(src)
    if bad:
        raise Bad("invalid-escape", base + bad.start())
    raw = unquote_to_bytes(src.replace(b"+", b" ") if form_mode else src)
    try:
        return raw.decode("utf-8", "strict")
    except UnicodeDecodeError as error:
        # Each escape or unescaped byte contributes exactly one output octet.
        origin = next(m.start() for i, m in enumerate(TOKEN.finditer(src)) if i == error.start)
        raise Bad("utf8", base + origin) from error


def expect(op, text):
    if op == "E":
        return [path(text), form(text)]
    src = text.encode()
    try:
        if op in ("P", "F"):
            return decode(src, op == "F")
        # Locate invalid components in wire order. For valid input, the pair
        # parser below (not this loop) determines ordering and empty semantics.
        for m in re.finditer(rb"[^&]+", src):
            key, sep, val = m[0].partition(b"=")
            decode(key, True, m.start())
            if sep:
                decode(val, True, m.start() + len(key) + 1)
        pairs = parse_qsl(text, keep_blank_values=True, errors="strict", separator="&")
        joined = "&".join(form(k) + "=" + form(v) for k, v in pairs)
        return [joined] + [[k, v] for k, v in pairs]
    except Bad as err:
        return ["error", *err.args]


def cases():
    # Every ASCII octet and boundaries of all UTF-8 lengths, as real strings.
    points = [*range(128), 128, 255, 256, 0x7ff, 0x800, 0xd7ff, 0xe000,
              0xfeff, 0xffff, 0x10000, 0x10ffff]
    tokens = list(map(chr, points)) + [
        "", "a+b c/d", "&=?#~*", "%25", "%2526", "🐋", "e\u0301", "élève",
        "\x00\r\n", "北京 +/%? 🔎", 'a"b\\c', "a" * 65535 + "😀+  ",
    ]
    for s in tokens:
        yield "E", s
        yield "P", path(s)
        yield "F", form(s)
        yield "Q", "键=" + form(s) + "&" + form(s) + "=+%2B&键="
    for i in range(256):
        for escape in (f"%{i:02x}", f"%{i:02X}"):
            value = "é+%2B%25" + escape
            yield "P", value
            yield "F", value
            yield "Q", "首=个&%E5%90%8D=" + value
            yield "Q", "=&" + value + "=🙂"
    for tail in ["%", "%0", "%G0", "%0g", "%%25", "%+4", "%\x00x", "%你",
                 "%80", "%C0%80", "%C1%BF", "%E0%9F%BF", "%ED%A0%80", "%F0%8F%BF%BF",
                 "%F4%90%80%80", "%F5%80%80%80", "%F0", "%F0%90", "%F0%90%80",
                 "%E2%82", "%E2%82+", "%C2é", "%ff%", "%ff%80%Z9", "%G0%FF"]:
        for start in ["", "宇🌐", "%00%26%3D中+%2B"]:
            text = start + tail
            yield "F", text
            yield "P", text
            yield "Q", "A=B&&X=" + text + "&%=x"
            yield "Q", "A=B&&" + text + "=%FF"
    for query in ["", "&", "&&", "=", "==", "=&&=", "a", "a==b", "a=1;b=2",
                  "&&a=1&a=&a&b=7&&", "a%26b=x%3Dy%26z", "?x=1#fragment",
                  "+=+&%2B=%2B&%20=%20", "裸=值&混+合=💾", "%FF=%&x",
                  "a=1&&x=%C0&b=%G0", "key=%26%3D&key=&=v&flag", "k=1&" * 2048]:
        yield "Q", query
    # Stable mixed raw/escaped input, both healthy and multi-fault.
    parts = ["a", "*", "%20", "+", "=", "&", "_", "~", "'", "%25", "%3D", "Ω", "雪",
             "😺", "%C3%A4", "%E2%82%AC", "%26", "%2b", "%00", "#", "%G", "%ff", "%", "%c2"]
    entropy = shake_256(b"Yavo D18 std/url case matrix").digest(1024 * 20)
    for pos in range(0, len(entropy), 20):
        chunk = entropy[pos:pos + 20]
        k = 20 if chunk[0] % 2 else len(parts)
        s = "".join(parts[n % k] for n in chunk)
        yield "Q", s
        yield "P", s
        yield "F", s
        yield "E", s
    for pos in (4095, 4096, 65535, 65536):
        for tail in ("%F0%9F%92%BE", "%25", "%", "%ED%A0%80"):
            yield "Q", "x=" + "a" * (pos - 2) + tail


def as_json(obj):
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":")).encode()


def matrix():
    counts = Counter()
    oracle = []
    wire = bytearray()
    for op, text in cases():
        value = expect(op, text)
        outcome = value[1] if isinstance(value, list) and value[0] == "error" and op != "E" else "ok"
        counts[op + "/" + outcome] += 1
        wire.extend(op.encode() + as_json(text) + b"\n")
        oracle.append(as_json(value) + b"\n")
    return bytes(wire), oracle, dict(sorted(counts.items()))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("binary", nargs="?", type=Path, help="compiled probe.yv; omit to emit oracle only")
    args = cli.parse_args()
    wire, oracle, counts = matrix()
    lock = dict(cases=len(oracle), breakdown=counts, bytes=len(wire),
                input_sha256=sha256(wire).hexdigest(),
                normalized_answers_sha256=sha256(b"".join(oracle)).hexdigest())
    if not args.binary:
        print(json.dumps(lock, indent=2))
        return
    if lock != json.loads((HERE / "golden.json").read_text()):
        raise SystemExit("URL oracle inputs or expected outputs changed")
    exe = args.binary.resolve(strict=True)
    digest = sha256(exe.read_bytes()).hexdigest()
    proc = subprocess.run([exe], input=wire, capture_output=True, timeout=90)
    if proc.returncode or proc.stderr:
        raise SystemExit(f"probe exited {proc.returncode}: {proc.stderr[:500]!r}")
    rows = proc.stdout.split(b"\n")
    if len(rows) != len(oracle) + 1 or rows[-1] != b"":
        raise SystemExit(f"expected {len(oracle)} terminated records, got {len(rows)-1}")
    for index, (answer, expected) in enumerate(zip(rows[:-1], oracle, strict=True)):
        if as_json(json.loads(answer)) + b"\n" != expected:
            raise SystemExit(f"record {index}: {wire.splitlines()[index][:100]!r}: "
                             f"expected {expected[:100]!r}, got {answer[:100]!r}")
    if digest != sha256(exe.read_bytes()).hexdigest():
        raise SystemExit("binary changed during test")
    print(json.dumps(dict(**lock, passed=len(oracle), binary_sha256=digest,
                          stdout_sha256=sha256(proc.stdout).hexdigest()), indent=2))


if __name__ == "__main__":
    main()

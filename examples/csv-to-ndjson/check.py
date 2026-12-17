"""Black-box byte oracle for the two already-built native converters (test only)."""
import argparse
import collections
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import random
import select
import shutil
import subprocess
import sys
import tempfile

USAGE = b"usage: csv-to-ndjson [--max-record-bytes N] [--] FILE\n"
LIMIT, CHUNK = 1 << 20, 65536
WRITE, READ = b"error: write\n", b"error: read byte 0\n"
SEED = 130013
NAME = "two words \u96ea.csv"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def expect(label, actual, expected):
    if actual != expected:
        def short(value):
            return (len(value), value[:160], sha(value)) if isinstance(value, bytes) else value
        raise AssertionError((label, short(actual), short(expected)))


def row(**fields):
    return (json.dumps(fields, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def oracle(data):
    # Strict reader for VALID records only. Invalid syntax and absolute positions
    # below are handwritten: Python's rejection policy is not Yavo's contract.
    reader = csv.reader(io.StringIO(data.decode(), newline=""), strict=True)
    keys = next(reader)
    if not keys or not all(keys) or len(set(keys)) != len(keys):
        raise AssertionError("faulty header fixture")
    return b"".join(row(**dict(zip(keys, item, strict=True))) for item in reader)


def generated():
    rng = random.Random(SEED)
    tokens = ["", " ", ",", '"', "\r", "\n", "\r\n", "\t", "\x00", "\b", "\f",
              "\x1f", "\\", "雪", "🦀", "\ufeff", "a", "Z", "0", "-1", "null", "=5+2"]
    for width in (1, 2, 7, 31):
        rows = [[f"field {i}" for i in range(width)]]
        for _ in range(64):
            rows.append(["".join(rng.choices(tokens, k=rng.randint(0, 14))) for _ in range(width)])
        for quoting in (csv.QUOTE_MINIMAL, csv.QUOTE_ALL):
            out = io.StringIO(newline="")
            csv.writer(out, quoting=quoting, lineterminator="\r\n").writerows(rows)
            data = out.getvalue().encode()
            if quoting == csv.QUOTE_ALL:
                data = data[:-2]
            yield f"random/{width}/{quoting}", data


def successes():
    for name, data in [
        ("header-only", b"x"), ("header-crlf", b"x,y\r\n"), ("one-empty", b'x\n""'),
        ("empty-columns", b"a,b,c\n,,\r\n,,x\nx,,\n,,"),
        ("quoted-lf-crlf-cr", b'a,b\r\n"line1\nline2\r\nline3\r","a""b"\r\n1,2'),
        ("after-close-eof", b'x\r\n""""'), ("after-close-comma", b'a,b\n"x",'),
        ("header-special", '"x,y","q""z","jl\n",雪\n,😄,0,false\n'.encode()),
        ("quoted-bom", '"\ufeffx"\n\ufeffabc'.encode()),
        ("spaces", b'A,a, a,a \n1, 2,  ,=2+2\n'),
        ("controls", b"nul\0key,tab\n\0\x01\x02\x07\x08\t\x0b\x0c\x1f\x7f,\\\\"),
        ("all-strings", b'x\ntrue\n001\n-0.5E-3\nnull\n[]\n{}'),
        ("reuse-short", b'a,b\n"ab""cd","first\nlast"\r\n,\n1,2\n,'),
        ("quoted-blocks", b'x\n"' + b'line\r\n' * 50000 + b'""z"\r\n'),
        ("long-exact", b"x\n" + b"a" * LIMIT + b"\r\nlast"),
    ]:
        yield name, data
    # Deliberately split two-byte punctuation and UTF-8 at the read boundary.
    for name, start, tail in [
        ("crlf", b"x\n", b"\r\nlast"), ("quote-pair", b'x\n"', b'""b"\nlast'),
        ("quoted-crlf", b'x\n"', b'\r\nb"\nlast'), ("closing", b'x\n"', b'"\nlast'),
        ("comma", b"x,y\n", b",z\n1,2"), ("header", b"", b"\r\nx"),
    ]:
        yield "split/" + name, start + b"a" * (CHUNK - 1 - len(start)) + tail
    for split in (1, 2, 3):
        yield f"split/utf8/{split}", b"x\n" + b"a" * (CHUNK - 2 - split) + "🦀\nz".encode()
    yield from generated()


def failures():
    for i, (data, code, offset) in enumerate([
        (b"", "missing-header", 0), (b"\n", "missing-header", 0), (b"\r\nx", "missing-header", 0),
        (b'""\n', "empty-header", 0), (b",x", "empty-header", 0), (b"x,", "empty-header", 2),
        (b'x,"",z\n', "empty-header", 2), (b'x,"x"\r\n', "duplicate-header", 2),
        ('"雪",x,雪'.encode(), "duplicate-header", 8), (b'"a""b","a""b"', "duplicate-header", 7),
        (b"x\n\n", "width", 2), (b"a,b\r\nx", "width", 6),
        (b"a,b\n\"abc\r\ndef\"\r\n", "width", 14), (b'a,b\n1,2,"3"', "width", 8),
        (b"x\na,", "width", 4), (b'x\n"a"b', "after-quote", 5), (b'x\n"a" ', "after-quote", 5),
        (b'x\na"b', "quote", 3), ('x\n雪"'.encode(), "quote", 5),
        (b'x\n"abc', "unclosed-quote", 6), (b'x\n"a""', "unclosed-quote", 6),
        (b"x\ra", "bare-cr", 1), (b"x\na\r", "bare-cr", 3), (b'x\n"a"\rX', "bare-cr", 5),
        (b"\xef\xbb\xbfx\n1", "bom", 0), (b"\xf0\x9f", "utf8", 0),
        (b"x\n" + b"," * 65535, "width", 3),
        (b"x\n" + b"," * 65536, "too-many-fields", 2 + 65535),
    ]):
        yield f"invalid/{i}/{code}", data, code, offset, b"", ()
    prefix = b"x\r\nok\r\n"
    out = b'{"x":"ok"}\n'
    for i, bad in enumerate((b"\xff", b"\x80", b"\xc0\x80", b"\xc2", b"\xe2(\xa1",
                             b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xf0\x90\x80")):
        yield f"utf8/{i}", prefix + b'"a' + bad, "utf8", len(prefix) + 2, out, ()
    for code, tail, offset in [
        ("utf8", b"\xe2\x82", CHUNK - 1), ("bare-cr", b"\rZ", CHUNK - 1),
        ("quote", b'a"', CHUNK), ("width", b',""', CHUNK),
    ]:
        data = prefix + b"a" * (CHUNK - 1 - len(prefix)) + tail
        yield "late/" + code, data, code, offset, out, ()
    for i, (n, data) in enumerate([(3, b"abcd"), (3, b'"a""b"'), (5, b'"a\r\nb"'),
                                   (2, "雪".encode()), (7, b'"abcde\rX'), (LIMIT, b"z" * (LIMIT + 1))]):
        args = () if n == LIMIT else ("--max-record-bytes", str(n))
        yield f"over-limit/{i}", prefix + data + b"\nlater", "record-too-large", len(prefix) + n, out, args
    yield "late/after-quote", prefix + b'"z"bad\nmore', "after-quote", len(prefix) + 3, out, ()
    yield "late/unclosed", prefix + b'"z"".', "unclosed-quote", len(prefix) + 5, out, ()
    yield "earlier-quote", prefix + b'a"b\xff', "quote", len(prefix) + 1, out, ()
    yield "late/width", prefix + b'x,y', "width", len(prefix) + 2, out, ()
    # First output batch already delivered; another good row is still pending
    # when the next record crosses the limit. Neither prefix may be lost.
    count = 9000
    head = b"x\n" + b"ok\n" * count
    yield "late/limit-after-flush", head + b"abcd", "record-too-large", len(head) + 3, out * count, (
        "--max-record-bytes", "3")
    yield "header-cap", b'"abc"\n', "record-too-large", 4, b"", ("--max-record-bytes", "4")


def exercise(binary, reverse, tmp):
    csv.field_size_limit(2 * LIMIT)
    witness = []
    def run(name, args, expected, *, exe=binary, stdin=b"", dest=subprocess.PIPE):
        p = subprocess.run([exe, *args], input=stdin, cwd=tmp, stdout=dest,
                           stderr=subprocess.PIPE, timeout=30)
        rc, result, err = expected
        for key, actual, wanted in (("exit", p.returncode, rc), ("stdout", p.stdout, result),
                                    ("stderr", p.stderr, err)):
            expect((name, key), actual, wanted)
        witness.append({"case": name, "exit": rc, "stdout_sha256": sha(result) if result is not None else None,
                        "stderr": err.decode()})
        return p.stdout

    def convert(name, data, expected, args=(), file=NAME):
        path = tmp / file
        path.write_bytes(data)
        def snapshot():
            st = path.stat()
            return st.st_ino, st.st_mtime_ns, sha(path.read_bytes())
        before = snapshot()
        result = run(name, [*args, file], expected)
        expect(name + "/source", snapshot(), before)
        witness[-1]["input_sha256"] = before[-1]
        return result

    for arg in ("--help", "-h"):
        run("usage/" + arg, [arg], (0, USAGE, b""))
    opt = "--max-record-bytes"
    for i, args in enumerate([[], ["--"], ["unknown", "extra"], ["--no-such-flag"], [opt], [opt, "1"],
                              [opt, "1", opt, "1", NAME], ["--help", NAME], ["-", NAME],
                              *([opt, n, NAME] for n in ("", "-2", "0", "+8", " 1", "1x", "16777217", "9" * 96))]):
        run(f"bad-usage/{i}", args, (2, b"", USAGE))
    for name, data in successes():
        convert(name, data, (0, oracle(data), b""))
    for name, data, code, offset, prefix, args in failures():
        convert(name, data, (3, prefix, f"error: byte {offset} {code}\n".encode()), args)
    for i, (data, n) in enumerate([(b'x\n"a\r\nb"\r\n', "6"), (b'x\n"a""b"', "6"),
                                    (b"x\r\ny\r\n", "0001"), ("x\n雪".encode(), "3"), (b"x\ny", "16777216")]):
        convert(f"exact/{i}", data, (0, oracle(data), b""), (opt, n))
    convert("dash-path", b"x\ny", (0, b'{"x":"y"}\n', b""), ("--",), "-file.csv")

    # Canonical CSV -> native NDJSON -> native CSV, and the reverse direction.
    # The original reverse CLI accepts literal comma-separated column names.
    for i, (fields, text, ndjson) in enumerate([
        ("x,y", b'x,y\n10,"line\r\n2"\n,"a""b"\n', b'{"x":"10","y":"line\\r\\n2"}\n{"x":"","y":"a\\"b"}\n'),
        ("key", b'key\n""\n\0\n"\r"\n', b'{"key":""}\n{"key":"\\u0000"}\n{"key":"\\r"}\n'),
    ]):
        expect("handwritten truth", oracle(text), ndjson)
        projected = convert(f"roundtrip/{i}/csv-json", text, (0, ndjson, b""))
        args = ["--fields", fields, "-"]
        run(f"roundtrip/{i}/json-csv", args, (0, text, b""), exe=reverse, stdin=projected)
        back = run(f"roundtrip/{i}/from-json", args, (0, text, b""), exe=reverse, stdin=ndjson)
        convert(f"roundtrip/{i}/from-csv", back, (0, ndjson, b""))

    for path in ("missing", "."):
        run("read/" + path, [path], (1, b"", READ))
    if os.name == "posix":
        os.mkfifo(tmp / "pipe")
        (tmp / "link").symlink_to(NAME)
        for path in ("pipe", "link"):
            run("read/" + path, [path], (1, b"", READ))
        rd, wr = os.pipe()
        os.close(rd)
        with os.fdopen(wr, "wb") as sink:
            run("write/EPIPE", [NAME], (1, None, WRITE), dest=sink)
        # The second row cannot fit into a pipe. Read the first whole row and
        # close immediately: partial writes must not swallow a subsequent EPIPE.
        data = b"x\nok\n" + b"z" * LIMIT + b"\n"
        (tmp / NAME).write_bytes(data)
        with subprocess.Popen([binary, NAME], cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, bufsize=0) as proc:
            try:
                if not select.select([proc.stdout], [], [], 10)[0]:
                    raise AssertionError("no output before timeout")
                first = proc.stdout.readline()
                proc.stdout.close()
                expect("first delivered", first, b'{"x":"ok"}\n')
                expect("late EPIPE", proc.wait(timeout=10), 1)
                expect("late EPIPE diagnostic", proc.stderr.read(), WRITE)
                witness.append({"case":"write/late-EPIPE", "exit":1, "first_sha256":sha(first)})
            finally:
                if proc.poll() is None:
                    proc.kill()
    if sys.platform == "linux":
        for arg in (NAME, "--help"):
            with open("/dev/full", "wb") as sink:
                run("write/ENOSPC/" + arg, [arg], (1, None, WRITE), dest=sink)
        # An earlier valid row must still be flushed on a later data error.
        # If that flush fails, report the write instead of hiding it.
        (tmp / NAME).write_bytes(b'x\ngood\n"unfinished')
        with open("/dev/full", "wb") as sink:
            run("write/ENOSPC-before-data-error", [NAME], (1, None, WRITE), dest=sink)
    return {"schema": "csv-to-ndjson-oracle/1", "platform": sys.platform, "seed": SEED,
            "forward_sha256": sha(binary.read_bytes()), "reverse_sha256": sha(reverse.read_bytes()),
            "passed": len(witness), "by_status": dict(collections.Counter(w["exit"] for w in witness)),
            "random_rows": 512, "cases": witness}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("binary", type=Path)
    ap.add_argument("reverse", type=Path)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="d13-oracle-") as tmp:
        if shutil.disk_usage(tmp).free < 3_000_000_000 + 8 * LIMIT:
            raise SystemExit("insufficient scratch space")
        print(json.dumps(exercise(args.binary.resolve(), args.reverse.resolve(), Path(tmp)), indent=2))

"""Linux black-box regression gate for NDJSON→CSV, no Yavo source imports."""
import argparse
import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import resource
import select
import signal
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
READ, WRITE = b"error: read\n", b"error: write\n"
PRE, POST = b'{"x":0}\r\n{"x":1}\n', b'{"x":2}'
ONE = ("--fields", "x", "-")
SKIP = ("--skip-invalid", *ONE)
LIMIT = 16 << 20


def digest(b):
    return sha256(b).hexdigest()


def row(fields):
    # CRLF dialect quotes lone CR as well as LF, then emit the specified LF terminator.
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\r\n").writerow(fields)
    return (out.getvalue()[:-2] + "\n").encode()


def projected(pairs, names):
    # Generate objects from raw token pairs instead of reparsing candidate output.
    last = {}
    for name, token in pairs:
        value = json.loads(token)
        last[json.loads(name)] = value if isinstance(value, str) else token
    obj = " { " + ", ".join(k + " : " + v for k, v in pairs) + " } "
    return obj.encode(), row([last.get(field, "") for field in names])


def valid():
    fields = ['x', '💻', 'x', '"', 'z', 'missing', 'y', '雪', 'x.y', 'a\rb']
    tokens = ['null', 'true', 'false', '-0.100E+009', '9' * 80, '123e-999999',
              '{ "n": [1, true, {"x":"a"}], "n":2 }', '[ "\\u0062", 0.2 ]',
              '""', '"雪山"', r'"\u00e9\u0000\ud83d\udcbb"',
              r'"\b\f\u0000,\r\n\t\/\"\\"', r'"\ud800\udc00\uDBFF\uDFFF"']
    aliases = ['"x"', r'"\u0078"', '"💻"', r'"\uD83D\uDCBB"', r'"\""',
               r'"\u0022"', '"雪"', r'"\u96ea"', r'"x\u002ey"', r'"a\rb"']
    lines, results = [], [row(fields)]
    for i in range(4 * len(aliases) * len(tokens)):
        # All spellings, duplicate requests, escapes, raw container and number tokens.
        pairs = [('"-"', '"ignored"'), ('"x"', 'true'), ('"💻"', '1'), ('"z"', 'null'),
                 ('"y"', tokens[(i + 5) % len(tokens)]),
                 (aliases[i % len(aliases)], tokens[i % len(tokens)])]
        if i % 2 == 0:
            pairs.reverse()
        line, expected = projected(pairs, fields)
        lines.append(line)
        results.append(expected)
    yield "mixed", ("--fields", ",".join(fields), "-"), b"\r\n".join(lines), b"".join(results)

    start = [('"x"', '"stale"'), ('"x\\u0000"', '"wrong"')]
    wide = [(f'"k{i}"', '{"x":0}') for i in range(1536)]
    line, expected = projected(start + wide + [(r'"\u0078"', '"last"')], ['x'])
    yield "wide", ONE, line, b"x\n" + expected

    lines, results = [], [b"x\n"]
    for n in (0, 1, 7, 8, 15, 16, 31, 32, 63, 64, 255, 4095, 4096, 8191, 65535, 1 << 20):
        for suffix in ('', '",\n雪💻', '\\'):
            raw = json.dumps("q" * n + suffix, ensure_ascii=True)
            line, expected = projected([('"x"', raw)], ['x'])
            lines.extend([line, b'{}'])
            results.extend([expected, b'""\n'])
    yield "reuse", ONE, b"\n".join(lines), b"".join(results)
    for container, left, right in (("array", "[", "]"), ("object", '{"x":', "}")):
        raw = left * 63 + 'true' + right * 63
        line, expected = projected([('"discard"', raw), ('"x"', raw)], ['x'])
        yield "depth64-" + container, ONE, line, b"x\n" + expected


def invalid():
    # Mark the first offending *byte* with |. Derive indexes before any JSON decoding.
    # Prefixing a valid selected member must never allow early success or partial output.
    for i, bad in enumerate([
        '|\ufeff{"x":1}', ' \t|[{}]', ' \t|', '{"x":1}\t|{}', '{"x":1,|}',
        '{"x":1,"a"|}', '{"x":1|"a":2}', '{"x":1,"a":[{},|]}',
        '{"x":1,"雪💻":[0,{"a":|}]}', '{"x":1,"a":{"x":1,|}}',
        '{"x":1,"a":0|1}', '{"x":1,"a":-|}', '{"x":1,"a":0.|}',
        '{"x":1,"a":2e+|}', '{"x":1,"a":tru|X}', '{"x":1,"a":|NaN}',
        '{"x":1,"a":"雪|\x00"}', '{"x":1,"a":"|\t"}', '{"x":1,"a":"💻|',
        r'{"x":1,"a":"\|q"}', r'{"x":1,"a":"\u00|G1"}',
        r'{"x":1,"a":"|\ud800"}', r'{"x":1,"a":"|\udfff"}',
        r'{"x":1,"a":"|\ud800\u1234"}', r'{"x":1,"a":"\ud800\ud|z00"}',
        r'{"x":1,"a":{"|\udc00":[]}}', r'{"x":1,"zz\|q":0}',
        r'{"x":1,"\u00|Z8":0}', r'{"x":"|\ud800","\u0078":true}',
        r'{"\u0078":[0,|],"x":false}', r'{"x":1,"\u0078":"\|z"}',
        r'{"x":1,"a":null,"a":[|}}',
        '{"x":1,"unused":' + '[' * 63 + '|[0]' + ']' * 63 + '}',
        '{"x":1,"unused":' + '{"x":' * 63 + '|{}' + '}' * 64,
        '{"x":1,"unused":"' + '界' * 32768 + r'\u123|Z"}',
        '{"x":"ok","' + 'k' * 8192 + '":false|',
        '{"x":1,"unused":' + '0,' + ','.join(f'"k{j}":0' for j in range(1024)) + ',"tail":|}',
    ]):
        prefix, suffix = bad.encode().split(b"|")
        yield f"bad-{i:02}", prefix + suffix, len(prefix)


def cases():
    for label, args, data, output in valid():
        yield label, args, data, (0, output, b"")
    for label, data, offset in invalid():
        stream = PRE + data + b"\r\n" + POST
        yield label, ONE, stream, (3, b"x\n0\n1\n", f"error: line 3 byte {offset}\n".encode())
        yield label + "-skip", SKIP, stream, (0, b"x\n0\n1\n2\n", b"skipped=1\n")
    bad = [data for _, data, _ in invalid()]
    yield "many-skip", SKIP, PRE + b"\n".join(bad) + b"\n" + POST, (
        0, b"x\n0\n1\n2\n", f"skipped={len(bad)}\n".encode())
    for i, fault in enumerate((b"\xff", b"\x80", b"\xc0\x80", b"\xed\xa0\x80",
                               b"\xf4\x90\x80\x80", b"\xe2\x82", b"\xf0\x9f\x92")):
        bad_utf8 = b'{"x":1,"ignored":"' + fault + b'"}\n'
        yield f"utf8-{i}", ONE, PRE + bad_utf8 + POST, (1, b"x\n0\n1\n", READ)
        yield f"utf8-skip-{i}", SKIP, PRE + b"[]\n" + bad_utf8 + POST, (1, b"x\n0\n1\n", READ)
    yield "utf8-eof", SKIP, PRE + b"\xf0\x9f", (1, b"x\n0\n1\n", READ)
    yield "precedence", ONE, PRE + b'{"x":}\n\xff', (3, b"x\n0\n1\n", b"error: line 3 byte 5\n")


def expect(got, expected, label):
    if got != expected:
        def short(values):
            return [(len(v), digest(v), v[:100]) if isinstance(v, bytes) else v for v in values]
        raise AssertionError((label, short(got), short(expected)))


def oracle():
    # No executable involved. Hash unambiguous, ordered case descriptions, not just stdout.
    hashes = sha256()
    n = 0
    for label, args, data, (code, out, err) in cases():
        hashes.update(json.dumps([label, args, digest(data), code, digest(out), err.decode()]).encode() + b"\n")
        n += 1
    return dict(cases=n, sha256=hashes.hexdigest(), offsets=dict((k, o) for k, _, o in invalid()))


def faults(binary):
    # Deny all writes at header; malformed input must not mask the write error.
    rd, wr = os.pipe()
    os.close(rd)
    with os.fdopen(wr, "wb") as pipe, open("/dev/full", "wb") as full:
        for out in (pipe, full):
            p = sp.run([binary, *ONE], input=b"\xff", stdout=out, stderr=sp.PIPE, timeout=10)
            expect((p.returncode, p.stderr), (1, WRITE), "header fault")

    # Wait for two complete rows before EOF, then close downstream during skip mode.
    with sp.Popen([binary, *SKIP], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, bufsize=0) as p:
        try:
            p.stdin.write(b"[]\n" + PRE)
            seen = b""
            while len(seen) < 6:
                if not select.select([p.stdout], [], [], 10)[0]:
                    raise AssertionError("no row before EOF")
                chunk = p.stdout.read(6 - len(seen))
                if not chunk:
                    break
                seen += chunk
            p.stdout.close()
            p.stdin.write(POST + b"\n")
            p.stdin.close()
            p.wait(timeout=10)
            expect((p.returncode, seen, p.stderr.read()), (1, b"x\n0\n1\n", WRITE), "late EPIPE")
        finally:
            if p.poll() is None:
                p.kill()

    # Mid-header, mid-UTF-8, mid-doubled-quote, and just before LF: no retry or skip summary.
    line, result = projected([('"x"', json.dumps('雪"a\n'))], ['x'])
    expected = b"x\n" + result
    cuts = (1, 4, 7, len(expected) - 1)
    for cut in cuts:
        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (cut, cut))
        with tempfile.TemporaryFile() as out:
            p = sp.run([binary, *SKIP], input=b"[]\n" + line, stdout=out, stderr=sp.PIPE,
                       preexec_fn=limit, timeout=10)
            out.seek(0)
            expect((p.returncode, out.read(), p.stderr), (1, expected[:cut], WRITE), f"cut-{cut}")
    return 3 + len(cuts)


def limited(binary):
    # A 64 MiB input stream under a 16 MiB child address-space limit (not an RSS claim).
    # Every 64th record has an invalid *unselected* value. No disk-sized fixture.
    def fill(suffix):
        prefix = b'{"x":17,"ignored":"'
        return prefix + b"q" * (1024 - len(prefix) - len(suffix)) + suffix
    block = fill(b'"}\n') * 63 + fill(b'\\q"}\n')
    stream = block * 1024
    expected = b"x\n" + b"17\n" * (63 * 1024)

    def cap():
        resource.setrlimit(resource.RLIMIT_AS, (LIMIT, LIMIT))

    p = sp.run([binary, *SKIP], input=stream, capture_output=True, preexec_fn=cap, timeout=120)
    expect((p.returncode, p.stdout, p.stderr), (0, expected, b"skipped=1024\n"), "limited")
    return dict(limit_as=LIMIT, bytes=len(stream), input_sha256=digest(stream),
                output_sha256=digest(p.stdout), stderr=p.stderr.decode(), status=p.returncode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path, help="omit for the independent oracle")
    parser.add_argument("--sanitized", action="store_true", help="exclude RLIMIT_AS for ASan")
    args = parser.parse_args()
    frozen = oracle()
    if args.binary is None:
        print(json.dumps(frozen, indent=2))
    else:
        if frozen != json.loads((HERE / "oracle.json").read_text()):
            raise AssertionError("fixture drift")
        exe = args.binary.resolve()
        for name, argv, stream, want in cases():
            p = sp.run([exe, *argv], input=stream, capture_output=True, timeout=30)
            expect((p.returncode, p.stdout, p.stderr), want, name)
        print(json.dumps(dict(binary_sha256=digest(exe.read_bytes()), oracle=frozen["sha256"],
                              passed=frozen["cases"], fault_passed=faults(exe),
                              memory=None if args.sanitized else limited(exe)), indent=2))

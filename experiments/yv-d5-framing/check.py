"""In-memory HTTP head fixtures. No sockets, subprocess services, or external requests."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MAX = 1048576
Q = "GET / HTTP/1.1\r\n"
H = "Host: 127.0.0.1\r\n"
R = "HTTP/1.1 200 OK\r\n"
L = "Content-Length: "
END = "\r\n\r\n"


def cases():
    def bad(mode, text, code, at, limit=MAX):
        return mode, limit, text, f"err {code} {at}"

    def good_req(target="/", host="127.0.0.1", fields=""):
        text = f"GET {target} HTTP/1.1\r\nhOsT:\t{host} \r\n{fields}\r\n"
        return "q", 0, text, "request " + target

    for name in ("127.0.0.1", "127.0.0.1:1", "localhost", "LocalHost:65535"):
        yield good_req("/a/b?x=%F0%9F%98%80&y=+Z", name, "Connection: Close\r\n")
    yield good_req("/!$&'()*+,;=:@/~-_.?a=?b", fields="Content-Length: 0\r\nX: \t\r\n")
    for value, limit in (("0", 0), ("0008", 8), ("1048576", MAX), ("0" * 7000, 0)):
        yield "r", limit, R + "cOntEnt-LENGTH:\t" + value + " " + END, f"response 200 {limit}"
    for status in (100, 101, 199, 200, 201, 204, 205, 206, 301, 304, 400, 404, 500, 599, 600):
        text = f"HTTP/1.1 {status} \r\n" + L + "0" + END
        if status in (100, 101, 199, 204, 205, 304, 600):
            yield bad("r", text, "UnsupportedStatus", 9)
        else:
            yield "r", 0, text, f"response {status} 0"
    for head, mode in ((Q + H + "\r\n", "q"), (R + L + "8" + END, "r")):
        for n in range(len(head)):
            yield bad(mode, head[:n], "UnexpectedEof", n)
        yield bad(mode, head + "x", "ExtraData", len(head))
        yield bad(mode, head.replace("\r\n", "\n", 1), "InvalidLine", head.index("\r"))
        yield bad(mode, head.replace("\r\n", "\rX", 1), "InvalidLine", head.index("\r"))
        for limit in (-1, MAX + 1):
            yield bad(mode, head, "InvalidLimit", 0, limit)

    start = Q + H + "X:"
    full = start + "." * (8192 - len(start) - len(END)) + END
    yield "q", 0, full, "request /"
    yield bad("q", full + "x", "HeadTooLarge", 8192)
    sixty_four = Q + H + "X:\r\n" * 63
    yield "q", 0, sixty_four + "\r\n", "request /"
    yield bad("q", sixty_four + "X:" + END, "HeadTooLarge", len(sixty_four))

    yield bad("q", "POST / HTTP/1.1" + END, "UnsupportedMethod", 0)
    yield bad("r", "HTTP/1.0 200 OK" + END, "UnsupportedVersion", 0)
    yield bad("q", "GET / HTTP/2" + END, "UnsupportedVersion", 5)
    yield bad("r", "HTTP/1.1 20x OK" + END, "InvalidStatus", 11)
    yield bad("r", "HTTP/1.1 200" + END, "InvalidStatus", 9)
    for target in ("", "*", "a", "/a#b", "/%", "/%A", "/%0G", "/a\\b", "/a\tb"):
        yield bad("q", f"GET {target} HTTP/1.1\r\n" + H + "\r\n", "InvalidTarget", 4)
    yield bad("q", "GET /雪 HTTP/1.1\r\n" + H + "\r\n", "InvalidLine", 5)
    yield bad("q", Q + "\r\n", "InvalidHost", len(Q))
    yield bad("q", Q + H + H + "\r\n", "InvalidHost", len(Q + H))
    for name in ("", "localhost:", "localhost:0", "localhost:-1", "localhost:65536",
                 "localhost:5:6", "127.0.0.1:00080", "localhost/x", "bad host"):
        yield bad("q", Q + "Host: " + name + END, "InvalidHost", len(Q))

    yield bad("r", R + "\r\n", "MissingLength", len(R))
    yield bad("q", Q + H + L + "1" + END, "UnexpectedBody", len(Q + H + L))
    yield bad("r", R + L + "10" + END, "BodyTooLarge", len(R + L) + 1, 9)
    yield bad("r", R + L + "9" * 7000 + END, "BodyTooLarge", len(R + L) + 6)
    for value, pos in (("", 0), ("-2", 0), ("+0", 0), ("1,1", 1), ("0x1", 1), ("9 9", 1)):
        yield bad("r", R + L + value + END, "InvalidLength", len(R + L) + pos)
    prefix = R + L + "1\r\n"
    for n in ("1", "2"):
        yield bad("r", prefix + "content-length:" + n + END, "DuplicateLength", len(prefix))

    for field, code in (("TrAnSfEr-EnCoDiNg: chunked", "UnsupportedTransferEncoding"),
                        ("TE: trailers", "UnsupportedTransferEncoding"),
                        ("Content-Encoding: gzip", "UnsupportedContentEncoding"),
                        ("Trailer: X", "UnsupportedTrailer"), ("Upgrade: x", "UnsupportedUpgrade"),
                        ("Expect: 100-continue", "UnsupportedExpect"),
                        ("Connection: keep-alive", "UnsupportedConnection")):
        for mode, first in (("r", prefix), ("q", Q + H)):
            yield bad(mode, first + field + END, code, len(first))
    first = R + "Connection: close\r\n"
    yield bad("r", first + "Connection: Close" + END, "UnsupportedConnection", len(first))
    yield bad("r", R + "Transfer-Encoding: chunked\r\n" + L + "1" + END,
              "UnsupportedTransferEncoding", len(R))
    yield bad("r", R + H + L + "0" + END, "InvalidHost", len(R))
    for field, pos in ((" Y: a", 0), ("\tz", 0), (": a", 0), ("X : a", 1),
                       ("X", 1), ("Bad@: z", 3), ("Z\t: 0", 1)):
        yield bad("q", Q + H + field + END, "InvalidHeader", len(Q + H) + pos)
    for c in (*range(9), 11, 12, *range(14, 32), 127, 233, 0x1F400):
        yield bad("q", start + chr(c) + END, "InvalidHeader", len(start))


def run(cwd, *cmd, rc=0):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", UBSAN_OPTIONS="halt_on_error=1")
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=180, env=env)
    if p.returncode != rc or p.stderr:
        raise AssertionError((cmd, p.returncode, p.stderr[:1200], p.stdout[:600]))
    return p.stdout


def check(work, yavo, local, cc):
    module = "httpframe" if local else "std/httpframe"
    entry = work / "probe.yv"
    entry.write_bytes((HERE / entry.name).read_bytes().replace(b"use std/httpframe", b"use " + module.encode()))
    if local:
        shutil.copyfile(ROOT / "std/httpframe.yv", work / "httpframe.yv")
    report = json.loads(run(work, yavo, "check", entry, "--json"))
    assert not report["diagnostics"] and len(report["sources"]) == (2 if local else 1), report
    for expr, code in [('parseHead("x", false)', "E0012"), ('parseHead("x", 0, 0)', "E0001"),
                       ('parseHead("x", true, "1")', "E0001"), ("validTarget(0)", "E0001")]:
        src = work / "reject.yv"
        src.write_text(f"use {module}\nfn main() {{ let v = httpframe.{expr} }}\n")
        result = json.loads(run(work, yavo, "check", src, "--json", rc=1))
        assert [d["code"] for d in result["diagnostics"]] == [code], (expr, result)
    print("4 compile rejects passed", flush=True)
    rows = list(cases())
    fixture = work / "heads.txt"
    with fixture.open("wb") as f:
        for mode, limit, head, _ in rows:
            data = head.encode()
            f.write(f"{len(data)} {limit} {mode}\n".encode() + data)

    def test(binary):
        actual = run(work, binary, fixture).decode("ascii").splitlines()
        assert len(actual) == len(rows), (len(actual), len(rows))
        for i, (_, _, head, expected) in enumerate(rows):
            assert expected == actual[i], (i, head[:120], expected, actual[i])
        accepted = sum(not line.startswith("err ") for line in actual)
        print(f"{binary.name}: {accepted} accepted; {len(rows)-accepted} rejected with exact code+offset", flush=True)

    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / (mode + (".exe" if os.name == "nt" else ""))
        run(work, yavo, "build", entry, "-o", binary, *flags)
        test(binary)
    if cc:
        c, binary = work / "probe.c", work / "asan-ubsan"
        run(work, yavo, "emit-c", entry, "-o", c)
        run(work, cc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-no-pie",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-DYV_ALLOC_CHECK",
            "-I", ROOT / "compiler/runtime", c, "-o", binary, "-pthread", "-lm")
        symbols = run(work, "nm", "-u", binary)
        assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
        test(binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--local-module", action="store_true", help="use local import on pre-D5 compiler")
    parser.add_argument("--sanitize-cc", help="Linux generated-C ASan/UBSan compiler")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-d5-framing-") as temp:
        check(Path(temp).resolve(), args.compiler.resolve(), args.local_module, args.sanitize_cc)

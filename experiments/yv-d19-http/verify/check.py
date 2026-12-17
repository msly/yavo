#!/usr/bin/env python3
"""Linux POST acceptance. The only provided argument is the native probe path."""
import argparse
import json
from pathlib import Path
import runpy
import select
import socket
import subprocess as sp
import time

# Reuse D5's control pipe, deadlines, fragmentation and live /proc fd oracle.
d5 = runpy.run_path(str(Path(__file__).resolve().parents[2] / "yv-d5-http-verify" / "check.py"))
IP, WAIT, CAP, HEAD = d5["IP"], d5["WAIT"], d5["CAP"], d5["HEAD"]
Session, pieces, to_eof = d5["Session"], d5["pieces"], d5["to_eof"]
assert IP == "127.0.0.1"
TARGET = b"/kv/%E6%9C%88?k=1&k=2"
UTF8 = '{"value":"月🌙"}'.encode()
REPEAT = 12
POST = b"POST " + TARGET + b" HTTP/1.1\r\nHost: 127.0.0.1\r\n"
GET = POST.replace(b"POST ", b"GET ")
CL = b"Content-Length: "
CLOSE = b"Connection: close\r\n\r\n"
MIME = b"Content-Type: application/json\r\n"
REASON = {200: "OK", 201: "Created", 400: "Bad Request", 404: "Not Found",
          413: "Content Too Large", 500: "Internal Server Error"}


def length(n):
    return CL + str(n).encode() + b"\r\n"


def response(status, n):
    return f"HTTP/1.1 {status} {REASON[status]}\r\n".encode() + length(n) + MIME + CLOSE


def err(code, offset=0):
    return f"err {code} {offset}\n".encode()


def local_parser(probe):
    # Only in-memory parser input for unsupported/malformed fields.
    digit = len(POST + CL)
    ok = lambda n: f"ok POST {n} ".encode() + TARGET + b"\n"
    empty = POST + length(0)
    cases = [
        (GET, 0, b"ok GET 0 " + TARGET + b"\n"),
        (GET + length(0), CAP, b"ok GET 0 " + TARGET + b"\n"),
        (GET + length(1), CAP, err("UnexpectedBody", len(GET + CL))),
        (empty, 0, ok(0)),
        (POST + b"cOnTeNt-LeNgTh:\t0012 \r\n", 12, ok(12)),
        (POST + length(CAP), CAP, ok(CAP)),
        (POST + length(CAP + 1), CAP, err("BodyTooLarge", digit + 6)),
        (POST + length(109), 9, err("BodyTooLarge", digit + 1)),
        (POST, CAP, err("MissingLength", len(POST))),
        (POST + CL + b"\r\n", CAP, err("InvalidLength", digit)),
        (POST + CL + b"+3\r\n", CAP, err("InvalidLength", digit)),
        (POST + CL + b"12x\r\n", CAP, err("InvalidLength", digit + 2)),
        (empty + length(0).lower(), CAP, err("DuplicateLength", len(empty))),
        (empty + b"Transfer-Encoding: chunked\r\n", CAP, err("UnsupportedTransferEncoding", len(empty))),
        (empty + b"Connection: keep-alive\r\n", CAP, err("UnsupportedConnection", len(empty))),
        (empty, -1, err("InvalidLimit")),
        (empty, CAP + 1, err("InvalidLimit")),
    ]
    for head, limit, expected in cases:
        run = sp.run([probe, str(limit)], input=head + b"\r\n", capture_output=True, timeout=WAIT)
        assert (run.returncode, run.stdout, run.stderr) == (0, expected, b""), (head, limit, run)
    return len(cases)


def split(head):
    # Split both header terminator and one UTF-8 scalar. Mix head and body in one send.
    cut = UTF8.index("🌙".encode()) + 2
    return [head[:3], head[3:-1], head[-1:] + UTF8[:cut], UTF8[cut:]]


def client(p):
    before = p.samples
    with socket.socket() as server:
        server.bind((IP, 0))
        server.listen()
        server.settimeout(WAIT)
        port = server.getsockname()[1]
        prefix = POST[:-2] + f":{port}\r\n".encode()

        def exchange(size, parts, expected, *, eof=False, progress=False):
            body = b"" if size == 0 else UTF8 if size == 1 else b'"' + b"x" * (size - 2) + b'"'
            want = prefix + length(len(body)) + MIME + CLOSE + body
            p.send(f"post {port} {200 if progress else 5000} {size}")
            peer, addr = server.accept()
            with peer:
                assert addr[0] == IP
                peer.settimeout(WAIT)
                pos = 0
                while pos < len(want):
                    block = peer.recv(min(65536, len(want) - pos))
                    assert block and block == want[pos:pos + len(block)], (pos, block[:80])
                    pos += len(block)
                started = time.monotonic()
                pieces(peer, parts, progress)
                if eof:
                    peer.shutdown(socket.SHUT_WR)
                p.expect(expected)
                if progress:
                    assert .1 <= time.monotonic() - started < 3
                assert to_eof(peer, 0) == b""
            p.checkpoint()

        p.send(f"post {port} 5000 {CAP + 1}")
        p.expect(err("BodyTooLarge", CAP))
        assert not select.select([server], [], [], 0)[0], "oversize POST opened a connection"
        p.checkpoint()
        exchange(0, [response(200, 0)], b"ok 200 0\n")
        exchange(CAP, [response(201, 2) + b"{}"], b"ok 201 2\n{}")
        for status in REASON:
            exchange(1, split(response(status, len(UTF8))), f"ok {status} {len(UTF8)}\n".encode() + UTF8)
        exchange(1, [response(200, 8)] + [b"x"] * 8, err("Timeout"), progress=True)
        h = response(200, 2)
        for _ in range(REPEAT):
            exchange(1, [h + b"{"], err("UnexpectedEof", len(h) + 1), eof=True)
            exchange(1, [h + b"{}"], b"ok 200 2\n{}")
        assert not select.select([server], [], [], 0)[0], "unexpected retry"
    return p.samples - before


def server(p):
    p.send("listen")
    port = p.port()
    p.checkpoint(1)
    before = p.samples

    def exchange(limit, parts, *, status=201, body=b"", method=b"POST", error=None, eof=False, progress=False):
        with socket.socket() as peer:
            peer.settimeout(WAIT)
            peer.connect((IP, port))
            p.send(f"accept {limit} {200 if progress else 5000} {status}")
            started = time.monotonic()
            pieces(peer, parts, progress)
            if eof:
                peer.shutdown(socket.SHUT_WR)
            got = to_eof(peer, HEAD + 2)
            if error:
                assert not got, got[:100]
                p.expect(error)
            else:
                assert got == response(status, 2) + b"{}", got[:100]
                p.expect(b"ok " + method + b" " + TARGET + f" {len(body)}\n".encode() + body)
            if progress:
                assert .1 <= time.monotonic() - started < 3
        p.checkpoint(1)

    for limit in (-1, CAP + 1):
        p.send(f"accept {limit} 500 200")
        p.expect(err("InvalidLimit"))
        p.checkpoint(1)
    exchange(0, [GET + CLOSE], method=b"GET", status=200)
    exchange(0, [POST + length(0) + CLOSE])
    h = POST + length(len(UTF8)) + CLOSE
    exchange(len(UTF8), split(h), body=UTF8)
    exchange(CAP, [POST + length(CAP) + CLOSE, b"x" * CAP], body=b"x" * CAP)
    exchange(9, [POST + length(10) + CLOSE], error=err("BodyTooLarge", len(POST + CL) + 1))
    exchange(CAP, [POST + length(8) + CLOSE] + [b"x"] * 8, error=err("Timeout"), progress=True)
    broken = POST + length(5) + CLOSE
    exchange(5, [broken + "月".encode() + b"\xe2", b"\x82"], error=err("InvalidUtf8", len(broken) + 3))
    exchange(2, [broken[:-1]], eof=True, error=err("UnexpectedEof", len(broken) - 1))
    exchange(2, [POST + length(2) + CLOSE + b"{}"], status=413, body=b"{}")
    for _ in range(REPEAT):
        exchange(CAP, [h + UTF8[:-1]], error=err("UnexpectedEof", len(h) + len(UTF8) - 1), eof=True)
        exchange(CAP, [h + UTF8], body=UTF8)
    count = p.samples - before
    p.send("close")
    p.expect(b"closed\n")
    p.checkpoint()
    return count


def main():
    if not __debug__:
        raise SystemExit("do not disable assertions")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("probe", type=Path)
    probe = ap.parse_args().probe.resolve(strict=True)
    result = {"parser": local_parser(probe)}
    with sp.Popen([probe], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, bufsize=0) as child:
        try:
            p = Session(child)
            result.update(client=client(p), server=server(p), fd_checks=p.samples, fd_baseline=p.baseline)
            p.send("quit")
            stdout, stderr = child.communicate(timeout=WAIT)
            assert (child.returncode, stdout, stderr) == (0, b"", b""), (child.returncode, stdout, stderr)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

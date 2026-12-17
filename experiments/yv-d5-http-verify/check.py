#!/usr/bin/env python3
"""Independent Linux loopback oracle. No URL/host/port argument or external fixture."""
import argparse
import os
from pathlib import Path
import select
import socket
import subprocess
import tempfile
import time

IP = "127.0.0.1"
CAP = 1 << 20
HEAD = 8192
TARGET = b"/v1/info?field=a%20b&n=2"
JSON = '{"message":"月🌙"}'.encode()
WAIT = 8
REPEAT = 32


def local_parser(probe):
    # Test unsupported framing *in memory*, not against a listening service.
    req = b"GET / HTTP/1.1\r\nHost: localhost\r\n"
    res = b"HTTP/1.1 200 OK\r\n"
    cl = b"Content-Length: 0\r\n"
    cases = [
        ("request", req, b"ok 0 0 /"),
        ("response", res + cl, b"ok 200 0 "),
        ("request", req + b"Bad Header: value\r\n", b"InvalidHeader"),
        ("request", req + b"X-Test: one\r\n two\r\n", b"InvalidHeader"),
        ("request", req + b"Host: localhost\r\n", b"InvalidHost"),
        ("request", req + b"Content-Length: 1\r\n", b"UnexpectedBody"),
        ("request", req.replace(b"HTTP/1.1", b"HTTP/1.0"), b"UnsupportedVersion"),
        ("request", req.replace(b"GET", b"POST"), b"UnsupportedMethod"),
        ("request", req + b"X: v\r\n" * 63, b"ok 0 0 /"),
        ("request", req + b"X: v\r\n" * 64, b"HeadTooLarge"),
        ("response", res, b"MissingLength"),
        ("response", res + cl + cl.lower(), b"DuplicateLength"),
        ("response", res + b"Content-Length: +1\r\n", b"InvalidLength"),
        ("response", res + b"Transfer-Encoding: chunked\r\n", b"UnsupportedTransferEncoding"),
        ("response", res + b"Content-Encoding: gzip\r\n" + cl, b"UnsupportedContentEncoding"),
        ("response", res + b"Connection: keep-alive\r\n" + cl, b"UnsupportedConnection"),
        ("response", res + b"Upgrade: h2c\r\n" + cl, b"UnsupportedUpgrade"),
    ]
    for kind, head, expected in cases:
        run = subprocess.run([probe, kind], input=head + b"\r\n", capture_output=True, timeout=WAIT)
        assert (run.returncode, run.stdout, run.stderr) == (0, expected + b"\n", b""), (kind, head[:128], run)
    return len(cases)


class Session:
    """One live process; a line protocol on pipes is independent of TCP framing."""
    def __init__(self, child):
        self.child = child
        self.fd_dir = Path(f"/proc/{child.pid}/fd")
        self.samples = 0
        self.expect(b"ready\n")
        self.baseline = len(os.listdir(self.fd_dir))
        assert self.baseline >= 3

    def checkpoint(self, listeners=0):
        # Read while the same process is blocked on its next command, NOT after exit.
        observed = os.listdir(self.fd_dir)
        assert len(observed) == self.baseline + listeners, (self.samples, observed, self.baseline, listeners)
        self.samples += 1

    def send(self, command):
        self.child.stdin.write((command + "\n").encode())
        self.child.stdin.flush()

    def expect(self, expected):
        deadline = time.monotonic() + WAIT
        fd = self.child.stdout.fileno()
        pos = 0
        while pos < len(expected):
            ready = select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]
            assert ready, ("probe timeout", expected[:60], pos)
            data = os.read(fd, min(65536, len(expected) - pos))
            assert data and data == expected[pos:pos + len(data)], (pos, data[:80], expected[pos:pos + 80])
            pos += len(data)

    def port(self):
        # The probe reports its own fresh listener before accepting any connections.
        fd = self.child.stdout.fileno()
        data = b""
        for _ in range(6):
            assert select.select([fd], [], [], WAIT)[0], "missing port"
            c = os.read(fd, 1)
            if c == b"\n":
                assert data.isdigit() and 0 < int(data) <= 65535
                return int(data)
            assert c.isdigit(), c
            data += c
        raise AssertionError("invalid port")


def pad(head, size):
    fill = size - len(head[:-2]) - len(b"X-Pad: \r\n\r\n")
    assert fill >= 0 and head.endswith(b"\r\n\r\n")
    wire = head[:-2] + b"X-Pad: " + b"x" * fill + b"\r\n\r\n"
    assert len(wire) == size
    return wire


def pieces(peer, parts, progress=False):
    peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    for n, part in enumerate(parts):
        if n:
            # Every fragment arrives before an *idle* timeout, but the full
            # message would exceed the original budget. Stop on peer close.
            if progress:
                if select.select([peer], [], [], .060)[0]:
                    assert n >= 2, "no partial progress observed before peer close"
                    break
            else:
                time.sleep(.005)
        peer.sendall(part)


def to_eof(peer, limit, *, allow_reset=False):
    out = bytearray()
    while len(out) <= limit:
        try:
            chunk = peer.recv(min(65536, limit + 1 - len(out)))
        except ConnectionResetError:
            if allow_reset and not out:
                return b""
            raise
        if not chunk:
            return bytes(out)
        out.extend(chunk)
    raise AssertionError(("unexpected extra bytes", out[:80]))


def client_tests(p):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind((IP, 0))
        server.listen()
        server.settimeout(WAIT)
        port = server.getsockname()[1]
        request = (b"GET " + TARGET + b" HTTP/1.1\r\nHost: 127.0.0.1:" + str(port).encode()
                   + b"\r\nConnection: close\r\n\r\n")

        def receive(parts, expected, *, eof=False, stall=False, over=False, progress=False):
            start = time.monotonic()
            p.send(f"get {port} {200 if stall or progress else 5000}")
            peer, addr = server.accept()
            with peer:
                assert addr[0] == IP
                peer.settimeout(WAIT)
                wire = bytearray()
                while len(wire) < len(request):
                    piece = peer.recv(len(request) - len(wire))
                    assert piece, wire
                    wire.extend(piece)
                assert wire == request, wire
                pieces(peer, parts, progress)
                if eof:
                    peer.shutdown(socket.SHUT_WR)
                # Normal responses must finish from Content-Length alone: keep this
                # side's write direction open until the Yavo client has returned.
                p.expect(expected)
                if stall or progress:
                    assert .1 <= time.monotonic() - start < 3
                assert to_eof(peer, 0, allow_reset=over) == b""
            p.checkpoint()

        def head(n):
            return f"HTTP/1.1 200 OK\r\ncOnTeNt-LeNgTh: {n}\r\nConnection: close\r\n\r\n".encode()

        def ok(body):
            return f"ok 200 {len(body)}\n".encode() + body

        h = head(len(JSON))
        cut = JSON.index("🌙".encode()) + 2
        receive([h[:8], h[8:16], h[16:-3], h[-3:-1], h[-1:] + JSON[:cut], JSON[cut:]], ok(JSON))
        receive([pad(head(0), HEAD)], ok(b""))
        receive([pad(head(0), HEAD + 1)], b"HeadTooLarge\n", over=True)
        large = b"0123456789abcdef" * (CAP // 16)
        receive([head(CAP) + large[:333], large[333:]], ok(large))
        receive([head(CAP + 1)], b"BodyTooLarge\n")
        receive([b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n"], b"ok 404 0\n")
        receive([h[:-1]], b"UnexpectedEof\n", eof=True)
        receive([h + JSON[:-1]], b"UnexpectedEof\n", eof=True)
        receive([h + JSON[:2]], b"Timeout\n", stall=True)
        receive([head(8)] + [b"x"] * 8, b"Timeout\n", progress=True)
        prefix = "月".encode()
        broken_head = head(len(prefix) + 2)
        receive([broken_head + prefix + b"\xe2", b"\x82"],
                f"InvalidUtf8 {len(broken_head) + len(prefix)}\n".encode())
        for i in range(REPEAT):
            receive([head(1)], b"UnexpectedEof\n", eof=True)
            body = f"retry-{i}".encode()
            receive([head(len(body)) + body], ok(body))


def server_tests(p):
    p.send("listen")
    port = p.port()
    p.checkpoint(1)
    request = (b"GET " + TARGET + b" HTTP/1.1\r\nHost: localhost:" + str(port).encode()
               + b"\r\nConnection: close\r\n\r\n")

    def send(parts, error=None, *, eof=False, stall=False, progress=False):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as peer:
            peer.settimeout(WAIT)
            peer.connect((IP, port))
            start = time.monotonic()
            p.send(f"accept {200 if stall or progress else 5000}")
            pieces(peer, parts, progress)
            if eof:
                peer.shutdown(socket.SHUT_WR)
            wire = to_eof(peer, HEAD + len(JSON), allow_reset=error == b"HeadTooLarge")
            if error:
                assert wire == b"", wire
                p.expect(error + b"\n")
                if stall or progress:
                    assert .1 <= time.monotonic() - start < 3
            else:
                h, body = wire.split(b"\r\n\r\n", 1)
                status, *fields = h.split(b"\r\n")
                assert status == b"HTTP/1.1 200 OK" and body == JSON, wire[:160]
                assert sorted(f.lower() for f in fields) == [
                    b"connection: close", b"content-length: " + str(len(JSON)).encode(),
                    b"content-type: application/json"], fields
                p.expect(b"ok " + TARGET + b"\n")
        p.checkpoint(1)

    p.send("accept 200")
    p.expect(b"Timeout\n")
    p.checkpoint(1)
    send([request[:2], request[2:18], request[18:-3], request[-3:-1], request[-1:]])
    send([pad(request, HEAD)])
    send([pad(request, HEAD + 1)], b"HeadTooLarge")
    send([request[:-1]], b"UnexpectedEof", eof=True)
    send([request[:-1]], b"Timeout", stall=True)
    send([request[i:i+8] for i in range(0, len(request), 8)], b"Timeout", progress=True)
    for _ in range(REPEAT):
        send([request[:2]], b"UnexpectedEof", eof=True)
        send([request])
    p.send("close")
    p.expect(b"closed\n")
    p.checkpoint()


def run(probe):
    count = local_parser(probe)
    with tempfile.TemporaryFile() as err, subprocess.Popen(
            [probe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, bufsize=0) as child:
        try:
            p = Session(child)
            client_tests(p)
            server_tests(p)
            assert p.samples == 20 + 4 * REPEAT
            p.send("quit")
            assert child.wait(timeout=WAIT) == 0 and not child.stdout.read()
            err.seek(0)
            assert not err.read(1), "unexpected stderr"
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            err.seek(0)
            diagnostics = err.read(4096)
            if diagnostics:
                print(diagnostics.decode(errors="replace"))
    print(f"{probe.name}: parser={count} retries={REPEAT} per role "
          f"fd_baseline={p.baseline} fd_checks={p.samples} pass")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("run without -O: assertions are part of the oracle")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("probes", nargs="+", type=Path)
    for executable in cli.parse_args().probes:
        run(executable.resolve())

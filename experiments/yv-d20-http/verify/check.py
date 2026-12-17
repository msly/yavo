#!/usr/bin/env python3
"""Independent Linux ownership oracle. No network addresses or ports as arguments."""
import argparse
from collections import Counter
import errno
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import time

d5 = runpy.run_path(str(Path(__file__).resolve().parents[2] / "yv-d5-http-verify" / "check.py"))
Session, to_eof, WAIT = d5["Session"], d5["to_eof"], d5["WAIT"]
IP = "127.0.0.1"
GET = b"GET /a HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n"
HEAD = b"POST /a HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 5\r\n\r\n"
POST = HEAD + '"月"'.encode()
REUSE = ("ok", "reject", "deadline", "close")
EARLY = ("abandon", "error")
WIRE = ("get", "get-only", "eof", "accept-timeout", "read-timeout")


def err(code, offset=0, os_code=0):
    return f"err {code} {offset} {os_code}\n".encode()


def response(body):
    return (b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode() +
            b"\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n" + body)


def sockets(p, live):
    p.checkpoint(live)
    fds = {int(fd.name): os.readlink(fd) for fd in p.fd_dir.iterdir()}
    active = {k: v for k, v in fds.items() if v.startswith("socket:[")}
    assert len(active) == live, active
    return active


def reused(old, new):
    # Same native fd number, different socket inode, not just the same fd count.
    assert len(old) == 1 and old.keys() == new.keys() and old != new, (old, new)


def connect(port):
    peer = socket.socket()
    peer.settimeout(WAIT)
    peer.connect((IP, port))
    assert peer.getsockname()[0] == IP
    return peer


def trial(p, mode, cleanup):
    p.send(mode)
    port = p.port()
    listener = sockets(p, 1)
    if mode == "listener":
        p.send("go")
        p.expect(cleanup + b"closed\n")
        sockets(p, 0)
        p.send("go")
        p.expect(b"reused\n")
        other = sockets(p, 1)
        reused(listener, other)
        p.send("go")
        p.expect(err("Closed") + b"survived\n")
        assert sockets(p, 1) == other
        p.send("go")
    elif mode == "accept-timeout":
        start = time.monotonic()
        p.send("go")
        p.expect(err("Timeout"))
        assert .1 <= time.monotonic() - start < 3
    else:
        with connect(port) as peer:
            data = {"get": GET, "get-only": HEAD, "read-timeout": HEAD, "eof": POST[:-1]}.get(mode, POST)
            peer.sendall(data)
            if mode == "eof":
                peer.shutdown(socket.SHUT_WR)
            start = time.monotonic()
            p.send("go")
            if mode in WIRE:
                expected = {"get": cleanup, "get-only": err("UnsupportedMethod"),
                            "eof": err("UnexpectedEof", len(data)), "read-timeout": err("Timeout")}
                p.expect(expected[mode])
            else:
                p.expect(b"held\n")
                held = sockets(p, 2)
                assert listener.items() <= held.items()
                p.send("go")
                if mode == "error":
                    p.expect(err("Application"))
                elif mode in REUSE:
                    first = {"ok": cleanup, "close": cleanup, "reject": err("UnsupportedStatus"),
                             "deadline": err("InvalidArgument")}
                    p.expect(first[mode] + b"closed\n")
                    assert sockets(p, 1) == listener
            expected_wire = response(b"{}") if mode in ("ok", "get") else b""
            assert to_eof(peer, len(expected_wire)) == expected_wire
            if mode == "read-timeout":
                assert .1 <= time.monotonic() - start < 3
        if mode in REUSE:
            with connect(port) as peer:
                peer.sendall(GET)
                p.send("go")
                p.expect(b"reused\n")
                other = sockets(p, 2)
                assert listener.items() <= other.items()
                conn = lambda fds: {fd: inode for fd, inode in fds.items() if fd not in listener}
                reused(conn(held), conn(other))
                p.send("go")
                p.expect(err("Closed") + cleanup)
                assert to_eof(peer, 512) == response(b"true")
    p.expect(b"done\n")
    sockets(p, 0)


def check(probe, audit=False, inject=False):
    # Repeat past the 256-slot TCP table size in one process. No after-exit fd checks.
    cases = list(WIRE) + ["listener", *REUSE, *EARLY] * 40
    counts = Counter(cases)
    env = os.environ.copy()
    env.pop("YV_D20_CLOSE_EIO", None)
    if inject:
        env["YV_D20_CLOSE_EIO"] = "1"
    with subprocess.Popen([probe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, bufsize=0, env=env) as child:
        try:
            p = Session(child)
            for n, mode in enumerate(cases):
                try:
                    trial(p, mode, err("Io", 0, errno.EIO) if inject else b"")
                except Exception as ex:
                    raise AssertionError((probe.name, inject, n, mode, str(ex))) from ex
            p.send("quit")
            out, log = child.communicate(timeout=WAIT)
            assert (child.returncode, out) == (0, b""), (child.returncode, out, log)
            expected = sum(1 if m == "accept-timeout" else 3 if m in REUSE else 2 for m in cases)
            want = f"socket_closes={expected} failed_closes=0 injections={expected if inject else 0}\n"
            assert log == (want.encode() if audit else b""), (log, want)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    return dict(cases=counts, total=len(cases), checks=p.samples, baseline=p.baseline,
                listener_fd_reuses=counts["listener"], connection_fd_reuses=sum(counts[m] for m in REUSE),
                close_audit=log.decode().strip() or None)


def main():
    if not __debug__:
        raise SystemExit("assertions required")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("probe", type=Path)
    ap.add_argument("--audit", type=Path, help="same probe linked with close_audit.c -Wl,--wrap=close")
    args = ap.parse_args()
    results = {"native": check(args.probe.resolve(strict=True))}
    if args.audit:
        binary = args.audit.resolve(strict=True)
        results["audit"] = check(binary, audit=True)
        results["audit_eio"] = check(binary, audit=True, inject=True)
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    main()

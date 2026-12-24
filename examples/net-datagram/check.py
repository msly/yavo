#!/usr/bin/env python3
"""Independent POSIX/Python UDP peer. No listener binds off the loopback."""
import argparse
from pathlib import Path
import selectors
import socket
import subprocess
import json


def run(binary, family, ip):
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.settimeout(2)
        sock.bind((ip, 0))
        p = subprocess.Popen([str(binary), ip], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(p.stdout, selectors.EVENT_READ)
                if not sel.select(5):
                    raise RuntimeError("no startup indication")
                header = p.stdout.readline()
            if not header.startswith(b"port="):
                raise RuntimeError((header, p.communicate(timeout=5)))
            peer = (ip, int(header[5:]))
            port = sock.getsockname()[1]
            expected = []
            for payload in [b"", bytes(range(16)), bytes(range(17)), b"\x00\xffpost"]:
                sock.sendto(payload, peer)
                if len(payload) > 16:
                    expected.append("truncated")
                    continue
                reply, addr = sock.recvfrom(128)
                if reply != payload or addr[:2] != peer:
                    raise RuntimeError(("wrong datagram", reply, addr, peer))
                expected.append(f"from={ip} port={port} bytes={len(payload)}")
            out, err = p.communicate(timeout=5)
            if p.returncode != 0 or err or out.decode().splitlines() != expected:
                raise RuntimeError((p.returncode, out, err, expected))
            # Surplus responses (e.g. an echoed truncated prefix) are not allowed.
            sock.settimeout(0.03)
            try:
                reply = sock.recvfrom(65535)
            except socket.timeout:
                pass
            else:
                raise RuntimeError(("surplus datagram", reply))
            return {"ip": ip, "sent": 4, "echoed": 3, "truncated": 1, "source_checked": True}
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("binary", type=Path)
    exe = ap.parse_args().binary.resolve(strict=True)
    for pair in [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")]:
        print(json.dumps(run(exe, *pair)))

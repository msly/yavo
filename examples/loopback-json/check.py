"""Golden CLI checks. Only the example opens sockets, on its own loopback port."""
import os
from pathlib import Path
import subprocess
import sys


def check(binary):
    usage = b"usage: loopback-json [FIELD]\n"
    greeting = '你好，"Yavo" 👋\n'.encode()
    cases = [
        ([], 0, greeting, b""),
        (["message"], 0, greeting, b""),
        (["name"], 0, b"Yavo\n", b""),
        (["features"], 0, b'["http","json"]\n', b""),
        (["Name"], 1, b"", b"error: field not found\n"),
        (["name&other=1"], 1, b"", b"error: field not found\n"),
        (["--help"], 0, usage, b""),
        (["-h"], 0, usage, b""),
        ([""], 2, b"", usage),
        (["--port"], 2, b"", usage),
        (["name", "message"], 2, b"", usage),
    ]
    for args, status, out, err in cases:
        p = subprocess.run([binary, *args], input=b"", capture_output=True, timeout=15)
        got = p.returncode, p.stdout, p.stderr
        if got != (status, out, err):
            raise AssertionError((args, got))
    passed = len(cases)
    if os.name == "posix":
        read, write = os.pipe()
        os.close(read)
        with os.fdopen(write, "wb") as broken:
            p = subprocess.run([binary], input=b"", stdout=broken,
                               stderr=subprocess.PIPE, timeout=15)
        if (p.returncode, p.stderr) != (1, b"error: write\n"):
            raise AssertionError(("broken pipe", p.returncode, p.stderr))
        passed += 1
    print(f"loopback-json: {passed} passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(strict=True))

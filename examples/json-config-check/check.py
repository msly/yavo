"""Black-box checks of the built example; no configuration in the caller's directory."""
from pathlib import Path
import subprocess
import sys
import tempfile


def exercise(exe, root):
    path = root / "batch file.json"
    passed = 0

    def expect(args, status, message):
        nonlocal passed
        p = subprocess.run([exe, *args], cwd=root, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=10)
        stdout, stderr = (message, "") if not status else ("", message)
        observed = (p.returncode, p.stdout, p.stderr)
        expected = (status, stdout.encode(), stderr.encode())
        if observed != expected:
            raise AssertionError((passed, observed, expected))
        passed += 1

    def valid(data, n=64, flag="false"):
        path.write_bytes(data)
        expect([path.name], 0, f"batchSize={n} dryRun={flag}\n")

    def invalid(data, reason):
        path.write_bytes(data)
        expect([path.name], 2, f"config: {reason}\n")

    expect([], 2, "usage: json-config-check FILE\n")
    expect(["unused", "extra"], 2, "usage: json-config-check FILE\n")
    expect(["missing"], 1, "config: cannot read file\n")
    valid(b'{"batchSize":64}')
    valid(rb'{"dryRun":true,"\u0062atchSize":1}', 1, "true")
    valid(b'  {"batchSize":4096, "dryRun":false}\r\n', 4096)
    invalid(b'{}', "missing batchSize")
    invalid(b'{"batchSize":1,"dryRun":null}', "expected dryRun boolean at byte 24")
    invalid(b'{"dryRun":"true","batchSize":1}', "expected dryRun boolean at byte 10")
    for value in (b"0", b"-1", b"4097", b'"2"', b"2.0", b"2e0", b"true",
                  b"{}", b"null", b"9223372036854775808"):
        invalid(b'{"batchSize":' + value + b'}', "expected batchSize integer 1..4096 at byte 13")
    invalid(b'{"batchsize":1}', "unknown-key at byte 1")
    invalid(rb'{"batchSize":1,"\u0062atchSize":2}', "duplicate-key at byte 15")
    invalid(b'{"batchSize":1,"batchSize":[1,]}', "value at byte 30")
    invalid(b'{"bad":0,"batchSize":}', "unknown-key at byte 1")
    invalid(b'{"batchSize":1} []', "trailing at byte 16")
    invalid(b'{"batchSize":1}\xff', "invalid UTF-8 at byte 15")
    invalid(b'{"batchSize":' + b'['*8 + b']'*8 + b'}', "depth at byte 20")
    exact = b'{"batchSize":64}'.ljust(65536)
    valid(exact)
    invalid(exact + b' ', "exceeds 65536 bytes")
    return passed


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print("json-config-check:", exercise(Path(sys.argv[1]).resolve(strict=True), Path(tmp)),
              "checks passed")

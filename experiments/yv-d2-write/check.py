"""Run against the built Yavo program, not a replacement implementation."""
import os
import subprocess
import sys

exe = sys.argv[1]
normal = subprocess.run([exe], capture_output=True, timeout=10)
assert (normal.returncode, normal.stdout, normal.stderr) == (
    0, b"before\n:middle:after\n", b""
), normal
print("PASS checked stdout ordering, empty writes, and EOF flush")
if os.path.exists("/dev/full"):
    with open("/dev/full", "wb", buffering=0) as full:
        result = subprocess.run([exe], stdout=full, stderr=subprocess.PIPE, timeout=10)
    assert (result.returncode, result.stderr) == (7, b""), result
    print("PASS /dev/full reports an io.Error")
reader, writer = os.pipe()
os.close(reader)
try:
    result = subprocess.run([exe], stdout=writer, stderr=subprocess.PIPE, timeout=10)
    assert (result.returncode, result.stderr) == (7, b""), result
finally:
    os.close(writer)
print("PASS closed consumer reports an io.Error, not a signal/panic")

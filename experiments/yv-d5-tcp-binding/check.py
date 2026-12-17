"""Check the new compiler-facing nominal result, arity and type layouts."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

probe = Path(__file__).with_name("probe.yv")
compiler = str(Path(sys.argv[1]).resolve())
base = probe.read_text()
cases = (
    (base.replace("tcp.connect(port, 100)", "tcp.connect(port)"), b"E0012"),
    (base.replace("tcp.read(inbound, 64, 100)", 'tcp.read(inbound, "64", 100)'), b"E0001"),
    (base.replace("tcp.write(outbound, bytes, 100)", 'tcp.write(outbound, "text", 100)'), b"E0001"),
    (base.replace("tcp.nowMs()", "tcp.nowMs(1)"), b"E0012"),
    (base.replace("    .Closed => return 3", ""), b"E0602"),
)
def check(source):
    return subprocess.run([compiler, "check", str(source)], capture_output=True, timeout=10)
ok = check(probe)
assert ok.returncode == 0, ok.stderr
with tempfile.TemporaryDirectory(prefix="yavo-tcp-binding-") as tmp:
    for i, (src, expected) in enumerate(cases):
        path = Path(tmp) / f"bad-{i}.yv"
        path.write_text(src)
        r = check(path)
        assert r.returncode and expected in r.stderr, (i, r)
if len(sys.argv) == 3:
    out = subprocess.run([str(Path(sys.argv[2]).resolve())], capture_output=True, timeout=3)
    assert (out.returncode, out.stdout, out.stderr) == (0, b"ready" + os.linesep.encode(), b""), out
print(f"TCP type probe plus {len(cases)} expected rejections passed")

"""Test v1 fail-closed limits without modifying any source file."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

binary = Path(sys.argv[1]).resolve(strict=True)
cases = [
    ("dense token limit.yv", b"x " * 524400, b"formatter token limit", 1),
    ("deep delimiter limit.yv", b"(" * 300 + b")" * 300, b"formatter delimiter depth limit", 1),
    ("physical trivia limit.yv", b"//\n" * 393400, b"formatter layout atom limit", 1),
    ("byte limit.yv", b" " * (16 * 1024 * 1024 + 1), b"input exceeds 16 MiB", 1),
]
results=[]
with tempfile.TemporaryDirectory(prefix="fmt bounds ") as tmp:
    for name, data, text, code in cases:
        path=Path(tmp)/name
        path.write_bytes(data)
        before=sha(path)
        p=subprocess.run([str(binary),"fmt",str(path)],capture_output=True, timeout=30)
        assert p.returncode==code and not p.stdout and text in p.stderr,(name,p.returncode,p.stderr[:220])
        assert sha(path)==before
        results.append(dict(case=name,bytes=len(data),exit=p.returncode,match=text.decode("ascii"),unchanged=True))
    if os.name == "posix":
        root = Path(tmp)
        actual = root/"real.yv"
        actual.write_bytes(b"fn main() {}\n")
        target = root/"alias.yv"
        target.symlink_to(actual)
        fifo = root/"queue.yv"
        os.mkfifo(fifo)
        before = sha(actual)
        for path in [target,fifo]:
            p=subprocess.run([str(binary),"fmt",str(path)],capture_output=True,timeout=3)
            assert p.returncode==1 and not p.stdout and b"expected a regular, non-link file" in p.stderr,(path,p)
            results.append(dict(case=path.name,exit=p.returncode,unchanged=True))
        assert target.is_symlink() and sha(actual)==before
print(json.dumps(results,indent=2))

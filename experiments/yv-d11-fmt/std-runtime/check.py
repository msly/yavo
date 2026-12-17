"""Compile both exact std implementations as ordinary local modules."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import sys

here = Path(__file__).resolve().parent
root = here.parents[2]
fmt, old = [Path(x).resolve(strict=True) for x in sys.argv[1:]]
paths = ("json", "csv")
def run(*args, cwd=root):
    return subprocess.run(args, check=True, cwd=cwd, capture_output=True, timeout=30)
def sha(data):
    return hashlib.sha256(data).hexdigest()
with tempfile.TemporaryDirectory(prefix="fmt actual std ") as scratch:
    dirs = [Path(scratch) / k for k in ("before","after")]
    records = {}
    for testing, path in enumerate(dirs):
        path.mkdir()
        records[path.name] = {k: "" for k in paths}
        for k in paths:
            source = root/"std"/(k+".yv")
            data = source.read_bytes() if not testing else run(fmt,"fmt",source).stdout
            (path/source.name).write_bytes(data)
            records[path.name][k] = sha(data)
        (path/"main.yv").write_bytes((here/"main.yv").read_bytes())
        run(old,"emit-c","main.yv","-o","program.c",cwd=path)
        run("cc","-std=gnu11","-O1","-fno-strict-aliasing","-DYV_ALLOC_CHECK",
            "-I",root/"compiler/runtime","program.c","-pthread","-lm","-o","program",cwd=path)
        proc = run(path/"program",cwd=path)
        assert proc.stdout == b"formatted std/json and std/csv: ok\n" and not proc.stderr
        records[path.name]["stdout_sha256"] = sha(proc.stdout)
    print(json.dumps(records,indent=2))

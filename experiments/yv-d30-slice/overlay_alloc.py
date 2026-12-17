#!/usr/bin/env python3
"""Re-run D29 allocator controls against a temporary generic module only."""
from pathlib import Path
import argparse
import hashlib
import subprocess
import sys
import tempfile

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("compiler",type=Path)
p.add_argument("--scratch",type=Path,required=True)
a=p.parse_args()
root=Path(__file__).resolve().parents[2]
std=(root/"std/iter.yv").read_bytes()
public=b"pub fn nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int of items"
prototype=b"pub fn nextAdjacent[T](items: []T, pos: inout Cursor) -> ?[]T of items"
assert std.count(public)==1
candidate=std.replace(public,prototype)
assert hashlib.sha256(candidate).hexdigest()=="90cce1734d9644078d8528d8f971613aaf7bd339ee3cc9cc0b0ea594e083002b"
historical=root/"experiments/yv-d29-iter/alloc"
with tempfile.TemporaryDirectory(dir=a.scratch.resolve(strict=True),prefix="d30-alloc-") as tmp:
    work=Path(tmp)
    (work/"iter.yv").write_bytes(candidate)
    (work/"probe.yv").write_bytes((historical/"probe.yv").read_bytes().replace(b"use std/iter",b"use iter",1))
    (work/"wrap.c").write_bytes((historical/"wrap.c").read_bytes())
    source=(historical/"check.py").read_text()
    anchor="root = here.parents[2]"
    assert source.count(anchor)==1
    (work/"check.py").write_text(source.replace(anchor,f"root = Path({str(root)!r})",1))
    subprocess.run([sys.executable,"-B",work/"check.py",a.compiler.resolve(strict=True),"--out",work],check=True,timeout=80)

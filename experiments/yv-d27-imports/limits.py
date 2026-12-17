#!/usr/bin/env python3
"""Reproduce related generic-inference limits without changing name lookup."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess as sp
import tempfile

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("before", type=Path)
ap.add_argument("after", type=Path)
ap.add_argument("--scratch", required=True, type=Path)
a = ap.parse_args()
compilers = [x.resolve(strict=True) for x in (a.before,a.after)]
owned = "use foo\nfn id[T](x: T) -> T { return x }\n"
pair = "use foo\nfn pick[T](x: T, y: T) -> T { return x }\n"
cases = [
    ("method-like-qualified", owned, "let _ = id(foo.len())", "E0001"),
    ("explicit-generic", owned, "let _ = id[bool](foo.len())", None),
    ("two-statements", owned, "let a = foo.len()\nlet _ = id(a)", None),
    ("named-return", owned, "let _ = id(foo.answer())", "E0001"),
    ("existing-optional-inference", pair, "let z: ?int = none\nlet _ = pick(z, foo.number())", None),
    ("known-optional-conflict", pair, "let z: ?int = none\nlet a = foo.number()\nlet _ = pick(z, a)", "E0001"),
]
with tempfile.TemporaryDirectory(dir=a.scratch) as tmp:
    root = Path(tmp)
    (root/"foo.yv").write_text("pub fn len() -> bool { return true }\n"
                                "pub fn answer() -> bool { return true }\n"
                                "pub fn number() -> int { return 3 }\n")
    results=[]
    for name, header, body, expected in cases:
        (root/"main.yv").write_text(header+"fn main() {\n"+body+"\n}\n")
        statuses=[]
        for exe in compilers:
            q=sp.run([exe,"check","main.yv","--json"],cwd=root,capture_output=True,timeout=20)
            errors=json.loads(q.stdout)["diagnostics"]
            assert (q.returncode,q.stderr)==(int(bool(expected)),b'')
            assert [d["code"] for d in errors]==([expected] if expected else [])
            statuses.append(q.stdout)
        assert statuses[0]==statuses[1]
        results.append(dict(name=name,code=expected or "accepted",
                            message=json.loads(statuses[0])["diagnostics"],
                            json_sha256=hashlib.sha256(statuses[0]).hexdigest()))
print(json.dumps(dict(before_after_byte_equal=len(results),cases=results),indent=2))

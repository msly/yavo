"""Replay original batch58 integration manifest without rewriting its oracle."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("compiler", type=Path)
p.add_argument("--work", type=Path, required=True)
opts = p.parse_args()
comp = opts.compiler.resolve(strict=True)
root = Path.cwd()
work = opts.work.resolve()
work.mkdir(parents=True, exist_ok=True)
env = dict(os.environ, TMPDIR=str(work), LC_ALL="C", YAVO_NO_CACHE="1")
tests = root / "selfhost/tests"
manifest = tests / "generics58/integration-cases.json"
cases = json.loads(manifest.read_bytes())["cases"]
assert len(cases) == 15 and len({c["id"] for c in cases}) == 15

def sha(data):
    return hashlib.sha256(data).hexdigest()

def run(argv, cwd=tests):
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, timeout=30)

rows = []
for case in cases:
    src = case["file"]
    assert sha((tests / src).read_bytes()) == case["source_sha256"], src
    chk = run([comp, "check", src, "--json"])
    checked = json.loads(chk.stdout)
    diag = checked["diagnostics"]
    errs = [d for d in diag if d["severity"] == "ERROR"]
    assert not chk.stderr and checked["source_sha256"] == case["source_sha256"]
    row = {"id": case["id"], "kind": case["kind"], "json_sha256": sha(chk.stdout),
           "diagnostics": diag}
    cfile = work / (case["id"] + ".c")
    output = run([comp, "emit-c", src, "-o", cfile])
    assert output.returncode == chk.returncode, (src, chk.returncode, output.stderr)
    if case["kind"] == "reject":
        assert chk.returncode == 1 and errs and errs[0]["code"] == case["diagnostic"]
        assert not cfile.exists()
        row["emit_stderr"] = output.stderr.decode()
    else:
        assert chk.returncode == 0 and not errs and not output.stderr
        exe = work / case["id"]
        built = run(["cc", "-std=c17", "-O2", "-I", root / "compiler/runtime",
                     cfile, "-pthread", "-lm", "-o", exe], work)
        assert built.returncode == 0, (src, built.stderr)
        result = run([exe], work)
        assert result.returncode == 0 and result.stdout == case["stdout"].encode()
        assert result.stderr == case["stderr"].encode()
        row.update(c_sha256=sha(cfile.read_bytes()), stdout=result.stdout.decode())
    rows.append(row)
print(json.dumps({"manifest_sha256": sha(manifest.read_bytes()), "passed": len(rows),
                  "runs": sum(r["kind"] == "run" for r in rows), "rows": rows},
                 ensure_ascii=False, indent=2))

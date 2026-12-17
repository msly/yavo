"""Verify the existing packaged-guide gate and run D42's standalone example."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("archive", type=Path)
p.add_argument("--work", type=Path, required=True)
a = p.parse_args()
root = Path.cwd()
work = a.work.resolve()
work.mkdir(parents=True, exist_ok=True)
archive = a.archive.resolve(strict=True)
sys.path.insert(0, str(root / "tools/release"))
import pipeline

def digest(data):
    return hashlib.sha256(data).hexdigest()

host = "x86_64-linux"
stem = archive.name.removesuffix(".tar.gz")
version = stem.removeprefix("yavo-").removesuffix("-linux-x64")
assert version.startswith("trial-")
receipt = pipeline.verify_bundle(archive.parent, host, version, "unverified")
pack = work / "pack"
pack.mkdir()
pipeline.check_bundled_guide(archive, host, pack)
with tarfile.open(archive, "r:gz") as tar:
    guide = tar.extractfile(stem + "/AGENTS.md").read()
before = subprocess.check_output(["git", "show", "e37d405:tools/release/AGENTS.md"])
fence = rb"^\x60\x60\x60yv example=[a-z0-9_/.]+\n.*?^\x60\x60\x60\n"
old_examples = re.findall(fence, before, re.M | re.S)
assert len(old_examples) == 5 and old_examples == re.findall(fence, guide, re.M | re.S)
sec = guide.decode().split("### 比较元组（E0501）\n", 1)[1].split("### 常用组合", 1)[0]
src = re.search(r"^```yv\n(.*?)^```\n", sec, re.M | re.S).group(1).encode()
assert src == (root/"examples/tuple-compare/main.yv").read_bytes()
project = work / "example"
entry = project / "tuple-compare/main.yv"
entry.parent.mkdir(parents=True)
entry.write_bytes(src)
calls = []
for args, expected in [(["check", "tuple-compare/main.yv"], b""),
                       (["run", "tuple-compare/main.yv"], b"left\nright\ntrue\n")]:
    proc = subprocess.run([str(pack/"yavo"), *args], cwd=project, capture_output=True, timeout=90)
    assert not proc.stderr and proc.stdout == expected and proc.returncode == 0, (
        args, proc.returncode, proc.stdout, proc.stderr)
    calls.append({"argv": args, "exit": proc.returncode, "stdout": proc.stdout.decode()})
official = json.loads((pack/"guide/receipt.json").read_bytes())
assert official["passed"] == official["total"] == 12
receipt.update(guide_sha256=digest(guide), old_tagged_examples_unchanged=5,
               official_checks=official["passed"], snippet_sha256=digest(src), calls=calls)
print(json.dumps(receipt, ensure_ascii=False, indent=2), file=sys.stderr)

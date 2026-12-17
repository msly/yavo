"""Freeze byte-level check parity, including the ordinary no-JSON production path."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys


def run(cmd, source, flags):
    p = subprocess.run([cmd, "check", source, *flags], capture_output=True, timeout=10)
    if p.returncode not in (0, 1):
        raise RuntimeError(f"{cmd} exited {p.returncode} on {source}")
    return (p.returncode, p.stdout, p.stderr)


def compare(corpus, old, new, flags):
    passing = 0
    digest = hashlib.sha256()
    diffs = []
    for item in corpus:
        source = item["path"]
        content = Path(source).read_bytes()
        if hashlib.sha256(content).hexdigest() != item["sha256"]:
            raise ValueError(f"frozen source changed: {source}")
        a, b = run(old, source, flags), run(new, source, flags)
        passing += a[0] == 0
        if a != b:
            diffs.append(source)
        digest.update(hashlib.sha256(repr((source, a)).encode()).digest())
    return dict(total=len(corpus), prior_ok=passing, byte_differences=diffs,
                baseline_sha256=digest.hexdigest())


if __name__ == '__main__':
    old, new = [str(Path(p).resolve(strict=True)) for p in sys.argv[1:]]
    manifest = Path("selfhost/tests/original-corpus.json").read_bytes()
    if hashlib.sha256(manifest).hexdigest() != "a6fef66afce2c2e2d87c6a7df3cd5b98e5bb33f41516c4e945db88931d5669b0":
        raise ValueError("frozen original corpus inventory changed")
    corpus = json.loads(manifest)["files"]
    results = {mode: compare(corpus, old, new, flags)
               for mode, flags in [('plain', []), ('json', ['--json'])]}
    print(json.dumps(results, indent=2))
    sys.exit(any(report["byte_differences"] for report in results.values()))

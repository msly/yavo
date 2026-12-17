"""Exercise the bounded queue through the real yv-search CLI. No fixtures on disk after exit."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def run(binary, root, jobs, expected, *, count=False, sink=subprocess.PIPE):
    args = [binary, "--jobs", str(jobs)]
    if count:
        args.append("--count")
    args.extend(["needle", root])
    proc = subprocess.run(args, stdout=sink, stderr=subprocess.PIPE, timeout=30)
    for name, actual, wanted in zip(
        ("status", "stdout", "stderr"), (proc.returncode, proc.stdout, proc.stderr), expected
    ):
        if actual != wanted:
            mismatch = ""
            if isinstance(actual, bytes) and isinstance(wanted, bytes):
                idx = next((i for i, (x, y) in enumerate(zip(actual, wanted)) if x != y),
                           min(len(actual), len(wanted)))
                mismatch = f": offset {idx}, got {actual[idx:idx+100]!r}, expected {wanted[idx:idx+100]!r}"
            else:
                mismatch = f": got {actual!r}, expected {wanted!r}"
            raise AssertionError(f"{args!r}: {name}{mismatch}; stderr={proc.stderr[:512]!r}")


def check(binary, root):
    # More files than the largest window. A slow first miss lets fast
    # later matches fill their one-row queues long before the writer drains.
    files = [root / f"{i:02}.txt" for i in range(37)]
    ordered = bytearray()
    counts = bytearray()
    for i, path in reversed(list(enumerate(files))):
        if i == 0:
            path.write_bytes(b"x" * (2 * 1024 * 1024))
        else:
            path.write_bytes(b"needle\n" * 301)
    for i, path in enumerate(files):
        n = 301 if i else 0
        counts.extend(f"{path}:{n}\n".encode())
        for line in range(1, n + 1):
            ordered.extend(f"{path}:{line}:needle\n".encode())

    cases = 0
    for jobs in (1, 2, 4, 16):
        run(binary, root, jobs, (0, ordered, b""))
        run(binary, root, jobs, (0, counts, b""), count=True)
        run(binary, files[0], jobs, (1, b"", b""))
        cases += 3

        # Failure while other workers are blocked on full queues: the
        # writer must close every outstanding sink before joining scope.
        if os.name == "posix":
            r, w = os.pipe()
            os.close(r)
            with os.fdopen(w, "wb") as pipe:
                run(binary, root, jobs, (2, None, b"error: write\n"), sink=pipe)
            cases += 1
        if Path("/dev/full").exists():
            with open("/dev/full", "wb") as sink:
                run(binary, root, jobs, (2, None, b"error: write\n"), sink=sink)
            cases += 1

    # Traversal errors and multiple invalid files retain their place, and
    # valid siblings after each failure are still visited.
    bad = ((3, b"\x00", "binary"), (6, b"\xff", "utf8"), (25, b"\x00", "binary"))
    diagnostics = bytearray()
    for i, data, kind in bad:
        path = files[i]
        path.write_bytes(data)
        diagnostics.extend(f"error: {kind}: {path}\n".encode())
        counts = counts.replace(f"{path}:301\n".encode(), b"")
    if os.name == "posix":
        (root / "32a\nextra").write_bytes(b"needle\n")
        diagnostics.extend(b"error: path contains newline\n")
    for jobs in (1, 2, 4, 16):
        run(binary, root, jobs, (2, counts, diagnostics), count=True)
        cases += 1
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-d3-queue-") as tmp:
        cases = check(args.binary.resolve(), Path(tmp))
    print(f"queue: {cases} checks passed (jobs 1, 2, 4, 16)")

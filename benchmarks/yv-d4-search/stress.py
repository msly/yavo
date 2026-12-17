"""Extra independent cases for recycled output slots / batch boundaries."""
import os
from pathlib import Path
import select
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yv-d3"))
import verify as d3

fx = d3.fx


def matrix(folder):
    # Reverse creation order; 67 files also leave an incomplete final batch.
    dense = [(f"burst/{i:03}", (f"hit {i:03} ".encode().ljust(255, b"x") + b"\n") * 128)
             for i in range(67)]
    for path, data in reversed(dense):
        fx.save(folder, path, data)
    rows, counts = fx.oracle(dense, "hit")
    # Slow invalid files precede faster invalid files. The errors are in DFS
    # order, not completion order. The UTF-8 error is >1 chunk after a hit.
    valid = [(f"mixed/{i:03}", b"hit\r\nhit") for i in range(73)]
    valid[0] = ("mixed/000", b"x" * (fx.LIMIT - 3) + b"hit\r\nhit")
    bad = [
        ("mixed/006a", b"hit\n" + b"x" * 70000 + b"\xff", "utf8"),
        ("mixed/007a", b"hit\0", "binary"),
        ("mixed/015a", b"x" * fx.LIMIT + b"y\n", "line-too-long"),
        ("mixed/031a", b"hit", "read"),
        ("mixed/032a", b"\xff", "utf8"),
        ("mixed/063a", b"\0", "binary"),
    ]
    for path, data in reversed(valid):
        fx.save(folder, path, data)
    for path, data, kind in reversed(bad):
        fx.save(folder, path, data)
        if folder and kind == "read":
            target = folder / path
            target.chmod(0)
            d3.require(not os.access(target, os.R_OK), "read denial not enforced")
    errors = "".join(f"error: {kind}: {path}\n" for path, _, kind in bad).encode()
    # Row mode keeps a valid prefix of a failed file; count mode omits it.
    mixed, _ = fx.oracle(valid[:7] + [("mixed/006a", b"hit\n")] + valid[7:], "hit")
    _, good = fx.oracle(valid, "hit")
    prefix = len(fx.oracle(dense[:9], "hit")[0]) + 7
    return {
        "dense": fx.output(["hit", "burst"], rows),
        "dense-count": fx.output(["-c", "hit", "burst"], counts),
        "late-close": fx.output(["hit", "burst"], rows[:prefix], b"error: write\n", 2),
        "slow": fx.output(["hit", "burst"], rows),
        "mixed-errors": fx.output(["hit", "mixed"], mixed, errors, 2),
        "mixed-count": fx.output(["-c", "hit", "mixed"], good, errors, 2),
    }


def backpressure(exe, folder, jobs, case, close):
    argv = [exe, "-j", str(jobs), *case["args"]]
    deadline = time.monotonic() + 30
    with subprocess.Popen(argv, cwd=folder, env=d3.d1.environment(), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        try:
            buf = bytearray()
            size = case["stdout_bytes"]
            time.sleep(.05)
            d3.require(p.poll() is None, "producer escaped backpressure")
            # stderr in these particular cases is at most one diagnostic.
            while len(buf) < size:
                remaining = deadline - time.monotonic()
                d3.require(remaining > 0 and select.select([p.stdout], [], [], remaining)[0],
                           "no progress under backpressure")
                chunk = os.read(p.stdout.fileno(), min(4096, size - len(buf)))
                d3.require(chunk, "early EOF")
                buf.extend(chunk)
                if not close:
                    time.sleep(.00025)
            if close:
                p.stdout.close()
            rest, err = p.communicate(timeout=deadline - time.monotonic())
            return p.returncode, bytes(buf) + (rest or b""), err
        finally:
            if p.poll() is None:
                p.kill()


def check(exe, folder, expected):
    passed = []
    for jobs in (1, 2, 4, 16):
        for name, case in expected.items():
            for repeat in range(3 if name in ("late-close", "mixed-count") else 1):
                label = f"{name}:j{jobs}:{repeat}"
                if name in ("slow", "late-close"):
                    actual = backpressure(exe, folder, jobs, case, name == "late-close")
                else:
                    actual = d3.run(exe, folder, case, jobs)
                d3.compare(label, *actual, case)
                passed.append(label)
    return passed

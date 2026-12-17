"""Linux-only independent FD oracle for the native Input probes."""
import json
import os
from pathlib import Path
import resource
import select
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]).resolve()
LIMIT = 12


def bounded():
    resource.setrlimit(resource.RLIMIT_NOFILE, (LIMIT, LIMIT))


def snapshot(pid, expected):
    proc = Path("/proc") / str(pid)
    owners = sorted((proc / "fd").iterdir())
    assert len(owners) == 3 + len(expected), owners
    files = {}
    for entry in owners:
        if int(entry.name) < 3:
            continue
        info = dict(line.split(":", 1) for line in
                    (proc / "fdinfo" / entry.name).read_text().splitlines())
        assert int(info["flags"], 8) & os.O_CLOEXEC
        assert int(info["pos"]) == 4
        files[entry.resolve()] = entry.name
    assert set(files) == expected, files


def observe(binary):
    targets = {HERE / (name + ".txt") for name in "abcd"}
    with sp.Popen([binary, "observe"], cwd=HERE, stdin=sp.PIPE, stdout=sp.PIPE,
                  stderr=sp.PIPE, bufsize=0, preexec_fn=bounded) as p:
        try:
            for i in range(300):
                for phase, expected in ((b"held\n", targets), (b"released\n", set())):
                    if not select.select([p.stdout], [], [], 5)[0]:
                        raise TimeoutError((i, phase))
                    actual = p.stdout.readline()
                    if actual != phase:
                        raise AssertionError((i, phase, actual))
                    snapshot(p.pid, expected)
                    p.stdin.write(b"+")
            out, err = p.communicate(timeout=5)
            assert (p.returncode, out, err) == (0, b"", b""), (p.returncode, out, err)
        except BaseException:
            p.kill()
            _, err = p.communicate()
            if err:
                sys.stderr.buffer.write(err)
            raise
    print(json.dumps(dict(binary=binary.name, nofile=LIMIT, held=300, released=300,
                          peak_at_barrier=7, after_each_release=3, workers=4,
                          pending_utf8_moves=1200, repeat_close=300, exit=0)))


def errors(binary, mode, cwd):
    p = sp.run([binary, mode], cwd=cwd, capture_output=True, timeout=10,
               preexec_fn=bounded)
    assert (p.returncode, p.stdout, p.stderr) == (0, b"", b""), p
    print(json.dumps(dict(binary=binary.name, mode=mode, nofile=LIMIT,
                          cases_per_path=300, paths=2, exit=p.returncode)))


if not __debug__:
    raise RuntimeError("run with asserts enabled")
with tempfile.TemporaryDirectory(dir=OUT) as tmp:
    root = Path(tmp)
    (root / "truncated").write_bytes(b"aaa\xf0\x9f\x98")
    (root / "invalid").write_bytes(b"aaa\xf0\x9f\x98\x80\xff")
    for build in sys.argv[2:]:
        observe(OUT / ("input_test-" + build))
        errors(OUT / ("failures-" + build), "malformed", root)
    if "san" in sys.argv[2:]:
        mode = "block" if os.getenv("TEST_INPUT_BLOCK") else "wrapped"
        errors(OUT / "wrapped-san", mode, HERE)

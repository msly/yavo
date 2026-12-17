"""Exercise the public batch API with a locally compiled child only."""
import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def rejects(compiler, cwd):
    cases = {
        "let _ = procbatch.runWindow(jobs, env, 250)": "E0012",
        "let _ = procbatch.runWindow(jobs, env, 250, false)": "E0001",
        "let _ = procbatch.runWindow(env, env, 250, 1)": "E0001",
        "let _ = procbatch.runWindow(jobs, jobs, 250, 1)": "E0001",
        "let _ = BatchCommand{program: 42}": "E0001",
        "let _: String = procbatch.runWindow(jobs, env, 250, 1) catch _ { return }": "E0001",
    }
    src = cwd / "reject.yv"
    for body, code in cases.items():
        src.write_text("use std/procbatch\nfn main() {\nlet jobs: Vec[BatchCommand] = []\n"
                       "let env: Vec[String] = []\n" + body + "\n}\n", encoding="utf-8")
        p = subprocess.run([compiler, "check", src], capture_output=True, timeout=20)
        if p.returncode != 1 or code.encode() not in p.stderr:
            raise AssertionError((body, p.returncode, p.stderr[:500]))
    print(f"{compiler.name}: {len(cases)} compile rejections passed")


def exercise(probe, fixture, cwd):
    with subprocess.Popen([probe, fixture], cwd=cwd, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env={**os.environ, "YV_NOT_INHERITED": "parent-only"}) as p:
        try:
            out, err = p.communicate(f"{p.pid}\n".encode(), timeout=35)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise
    if (p.returncode, out, err) != (0, b"procbatch ok\n", b""):
        raise AssertionError((p.returncode, out[:500], err[:2000]))
    markers = {"paused", *(f"ready-{i:x}" for i in range(16))}
    if {f.name for f in cwd.iterdir()} != markers:
        raise AssertionError(list(cwd.iterdir()))
    print(f"{probe.name}: limits, argv/env/stdin, gate x16, ordered mixed statuses, "
          "timeout, 16 x 2 MiB, no residual fixture passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("probes", type=Path, nargs="+")
    args = parser.parse_args()
    if args.compiler:
        with TemporaryDirectory() as cwd:
            rejects(args.compiler.resolve(), Path(cwd))
    for probe in args.probes:
        with TemporaryDirectory() as cwd:
            exercise(probe.resolve(), args.fixture.resolve(), Path(cwd))

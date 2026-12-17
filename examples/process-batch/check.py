"""Black-box CLI acceptance. Only fixture.py is used as a child program."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


USAGE = (b"usage: process-batch [-j N | --jobs N] [--timeout-ms MS] [--limit-bytes B] "
         b"-- PROGRAM [ARG...] [::: PROGRAM [ARG...]]...\n")
HELP = (USAGE + b"Direct argv, no shell or PATH lookup. Windows: explicit .exe path required.\n"
        b"Jobs: 1..16 (default 1). Per child: 30000 ms, 65536 bytes per stream by default.\n"
        b"Jobs * limit <= 8388608. Zero limit discards both streams while draining.\n"
        b"Ordered NDJSON. Exit 0: all passed, 1: job failed, 2: usage or output error.\n")
FIXTURE = Path(__file__).resolve().with_name("fixture.py")


def child(*args):
    return [sys.executable, "-I", "-X", "utf8", str(FIXTURE), *map(str, args)]


def commands(*jobs):
    argv = []
    for job in jobs:
        argv.extend([":::" if argv else "--", *job])
    return argv


def row(stdout="", stderr="", *, code=0, out_cut=False, err_cut=False,
        sig=0, timeout=False, error=None):
    return dict(code=code, signal=sig, timed_out=timeout, stdout=stdout, stderr=stderr,
                stdout_truncated=out_cut, stderr_truncated=err_cut, error=error)


def equal(label, got, want):
    if got != want:
        raise AssertionError((label, repr(got)[:500], repr(want)[:500]))


def exercise(binary, root):
    count = 0

    def run(args, exit_code, stderr=b"", *, sink=subprocess.PIPE):
        nonlocal count
        p = subprocess.run([binary, *args], cwd=root, timeout=20, input=b"not child input",
                           env=dict(os.environ, BATCH_SENTINEL="not child env"),
                           stdout=sink, stderr=subprocess.PIPE)
        equal(("exit", args[:6], p.stderr[:300]), p.returncode, exit_code)
        equal("stderr", p.stderr, stderr)
        count += 1
        return p.stdout

    def check(args, status, *expected):
        data = run(args, status)
        lines = data.split(b"\n")
        equal("LF", lines.pop(), b"")
        equal("rows", len(lines), len(expected))
        for index, (line, want) in enumerate(zip(lines, expected), 1):
            obj = json.loads(line)
            equal("index", obj.pop("index"), index)
            duration = obj.pop("elapsed_ms")
            detail = obj.pop("detail")
            if type(duration) is not int or duration < 0 or (want["timed_out"] and duration < 1000):
                raise AssertionError(("elapsed_ms", duration))
            if type(detail) is not int or (detail <= 0 if want["error"] == "launch" else detail != 0):
                raise AssertionError(("detail", detail))
            for flag in ("timed_out", "stdout_truncated", "stderr_truncated"):
                equal(flag, type(obj[flag]), bool)
            equal(("row", index), obj, want)

    for flag in ("--help", "-h"):
        equal("usage", run([flag], 0), HELP)
    first = child("mark", "never")
    for args in ([], ["--"], ["--", ""], ["--", ":::"], first, [*commands(first), ":::"],
                 commands(first, [], first), commands(first, [""]), ["-j"], ["--timeout-ms"],
                 ["--limit-bytes"], ["--bogus", "1", *commands(first)]):
        equal("bad usage", run(args, 2, USAGE), b"")
    for flag, start, boundaries in (("-j", "1", ["0", "17"]),
                                    ("--timeout-ms", "1", ["0", "2147483648"]),
                                    ("--limit-bytes", "0", ["8388609"])):
        for bad in [*boundaries, "", " 1", "+1", "-1", "1x", "99999999999999999999"]:
            equal("bad value", run([flag, bad, *commands(first)], 2, USAGE), b"")
        again = "--jobs" if flag == "-j" else flag
        equal("duplicate", run([flag, start, again, start, *commands(first)], 2, USAGE), b"")
    equal("budget", run(["--jobs", "2", "--limit-bytes", "4194305", *commands(first)], 2, USAGE), b"")
    equal("no side effects", (root / "never").exists(), False)

    args = ["", "two words", '"quoted"', "trailing\\", "雪", ";", "*", "$HOME", ">never",
            "a:::b", "--", "-j", "--timeout-ms", "--help", "a\nb"]
    check(commands(child("argv", *args), child("state")), 0,
          row(json.dumps(args, ensure_ascii=False)), row("clean"))
    equal("no redirection", (root / "never").exists(), False)
    check(["--jobs", "002", *commands(child("pair", "first", "second"),
                                     child("pair", "second", "first"),
                                     child("after", "first", "second"))],
          0, row("first"), row("second"), row("after"))
    check(["--timeout-ms", "2147483647", "--limit-bytes", "8388608",
           *commands(child("bytes"))], 0, row('雨\r\n\t\0"\\', {"hex": "ff007a0a"}))
    check(["--limit-bytes", "2", *commands(child("bytes"))], 0,
          row({"hex": "e99b"}, {"hex": "ff00"}, out_cut=True, err_cut=True))

    huge = 2 * 1024 * 1024 + 17
    for cap in (0, 4093, 65536):
        opts = [] if cap == 65536 else ["--limit-bytes", str(cap)]
        check(["-j", "2", *opts, *commands(child("streams", huge, huge, 7),
                                           child("streams", cap, cap + 1, 0),
                                           child("streams", cap + 1, cap, 0))],
              1, row("o" * cap, "e" * cap, code=7, out_cut=True, err_cut=True),
              row("o" * cap, "e" * cap, err_cut=True), row("o" * cap, "e" * cap, out_cut=True))

    check(["-j", "2", *commands([str(root / "missing.exe")], child("streams", 3, 5, 12),
                                child("state"))], 1, row(code=-1, error="launch"),
          row("ooo", "eeeee", code=12), row("clean"))
    after = child("reaped", "normal.pid", "timeout.pid") if os.name == "posix" else child("state")
    check(["--jobs", "2", "--timeout-ms", "1000",
           *commands(child("timeout"), child("mark", "normal.pid"), after)],
          1, row("started\n", "waiting\n", code=-1, timeout=True), row(),
          row("reaped" if os.name == "posix" else "clean"))
    if os.name == "posix":
        check(commands(child("signal")), 1, row(code=-1, sig=signal.SIGTERM))
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as sink:
            run(["-j", "2", *commands(child("streams", huge, huge, 0),
                                      child("mark", "ran"), first)], 2, b"error: write\n", sink=sink)
        equal("current window completed", (root / "ran").exists(), True)
        equal("later window not started", (root / "never").exists(), False)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    executable = parser.parse_args().binary.resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        print(f"process-batch: {exercise(executable, Path(temp))} checks passed")

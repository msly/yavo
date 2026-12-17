"""Independent Linux D6 argv contract, including a frozen D5 output oracle."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

SEARCH, BATCH = "yv-search", "process-batch"
HERE = Path(__file__).resolve().parent
USAGE = {
    SEARCH: b"usage: yv-search [--count] [--jobs N] [--] PATTERN PATH\n",
    BATCH: (b"usage: process-batch [-j N | --jobs N] [--timeout-ms MS] [--limit-bytes B] "
            b"-- PROGRAM [ARG...] [::: PROGRAM [ARG...]]...\n"),
}
BAD = ["", "-", "--", "+1", "-1", "-0", " 1", "\t1", "1 ", "1\n", "1e0", "1.0", "1_0",
       "1x", "０", "١", "0x1", "1,0", "9223372036854775808", "9"*96, "--help", "--jobs"]


def search():
    for args in ([], ["-"], ["--"], ["-j"], ["-c"], ["--jobs"], ["--jobs", "--"],
                 ["-j", "2", "--"], ["x"], ["", "f"], ["x", ""], ["x", "f", "--"],
                 ["-j2", "x", "f"], ["--jobs=2", "x", "f"], ["--", "-x"],
                 ["--help", "f"], ["-h", "x", "f"], ["-x", "f"], ["--", "x", "f", "x"]):
        yield args, 2
    for first in ("-j", "--jobs"):
        for second in ("-j", "--jobs"):
            yield [first, "1", "-c", second, "2", "x", "f"], 2
        for bad in (*BAD, "0", "00", "17", "0017"):
            yield [first, bad, "x", "f"], 2
        for val in ("1", "02", "16", "0"*50 + "1"):
            yield [first, val, "-c", "x", "f"], 0
            yield ["--count", first, val, "--", "-x", "f"], 0
    for first in ("-c", "--count"):
        for second in ("-c", "--count"):
            yield [first, "--jobs", "1", second, "x", "f"], 2
    for literal in ("--", "-x", "-j", "--count", "--help", "-", "雪"):
        yield ["--", literal, "f"], 0
    for args in (["-h"], ["--help"], ["x", "-j"], ["x", "--"], ["x", "f"]):
        yield args, 0
    yield ["--count", "miss", "f"], 1
    yield ["x", "absent"], 2


def batch():
    # Only these locally supplied fixture invocations are ever valid commands.
    never = ["@python", "-I", "fixture.py", "mark", "never"]
    end = ["--", *never]
    for args in ([], ["--"], ["--", ""], ["--", ":::"], [*end, ":::"],
                 [*end, ":::", "", "arg"], [*end, ":::", ":::", *never],
                 ["-j", "1"], ["--jobs", "2", *never], ["-x", "1", *end],
                 ["--jobs=2", *end], ["-j2", *end], ["--help", *end],
                 ["--jobs", "2", "--limit-bytes", "4194305", *end]):
        yield args, 2
    for flag, minimum, maximum in (("-j", 1, 16), ("--jobs", 1, 16),
                                  ("--timeout-ms", 1, 2147483647), ("--limit-bytes", 0, 8388608)):
        yield [flag], 2
        yield [flag, *end], 2
        for bad in dict.fromkeys([*BAD, str(minimum-1), str(maximum+1)]):
            yield [flag, bad, *end], 2
        for again in (("-j", "--jobs") if flag in ("-j", "--jobs") else (flag,)):
            yield [flag, str(minimum), again, str(minimum), *end], 2
    for flag in ("-h", "--help"):
        yield [flag], 0
    child = ["@python", "-I", "-X", "utf8", "fixture.py", "argv",
             "--", "-j", "0", "--help", "--jobs", "-1", "--limit-bytes", "", "雪",
             "a:::b", "\n", "$HOME", "two words"]
    for opts in ([], ["--jobs", "001"], ["-j", "0"*50+"1"], ["--limit-bytes", "0"],
                 ["--jobs", "16", "--limit-bytes", "524288"],
                 ["--timeout-ms", "2147483647", "-j", "2", "--limit-bytes", "4194304"],
                 ["--limit-bytes", "08388608", "--jobs", "1", "--timeout-ms", "5000"]):
        yield [*opts, "--", *child], 0
    yield ["-j", "02", "--", *child, ":::", "@python", "-I", "fixture.py", "streams", "1", "2", "7"], 1


def canonical(exe, root, argv, status):
    args = [sys.executable if a == "@python" else a for a in argv]
    p = subprocess.run([exe, *args], cwd=root, input=b"", capture_output=True, timeout=10)
    if p.returncode != status or (root / "never").exists():
        raise AssertionError((exe.name, argv, p.returncode, p.stdout[:200], p.stderr[:200]))
    out = p.stdout
    if status == 2:
        expected = b"error: walk: absent\n" if argv == ["x", "absent"] else USAGE[exe.name]
        if (out, p.stderr) != (b"", expected):
            raise AssertionError((exe.name, argv, p))
    elif p.stderr:
        raise AssertionError((argv, p.stderr))
    timed = exe.name == BATCH and status < 2 and argv not in (["-h"], ["--help"])
    if timed:
        if len(out.splitlines()) != 1 + argv.count(":::"):
            raise AssertionError((argv, out))
        for line in out.splitlines():
            ms = json.loads(line)["elapsed_ms"]
            if type(ms) is not int or ms < 0:
                raise AssertionError((argv, ms))
        # Only this top-level integer varies. Keep field order, bytes and final LF.
        out, count = re.subn(rb',"elapsed_ms":[0-9]+,"timed_out":', b',"elapsed_ms":0,"timed_out":', out)
        if count != len(out.splitlines()):
            raise AssertionError((argv, count))
    return [argv, p.returncode, out.decode("utf-8"), p.stderr.decode("utf-8")], timed


def exercise(bins, source):
    summary = {}
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for name in ["f", "-j", "--"]:
            (root / name).write_bytes("x -x --count --help -j\r\n雪".encode())
        (root / "fixture.py").write_bytes((source / "examples/process-batch/fixture.py").read_bytes())
        for cli, gen in ((SEARCH, search), (BATCH, batch)):
            seen, rows, norm, codes = set(), [], 0, Counter()
            for argv, code in gen():
                if tuple(argv) in seen:
                    raise AssertionError(("duplicate", argv))
                seen.add(tuple(argv))
                row, timed = canonical(bins / cli, root, argv, code)
                rows.append(row)
                norm += timed
                codes[code] += 1
            data = json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode()
            summary[cli] = {"cases": len(rows), "raw_cases": len(rows)-norm, "elapsed_only": norm,
                            "status": {str(k): v for k, v in sorted(codes.items())},
                            "argv_status_stdout_stderr_sha256": sha256(data).hexdigest()}
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Yavo checkout containing the original fixture")
    parser.add_argument("bins", type=Path, help="directory containing both executable names")
    options = parser.parse_args()
    result = exercise(options.bins.resolve(strict=True), options.source.resolve(strict=True))
    print(json.dumps(result, indent=2, sort_keys=True))
    if result != json.loads((HERE / "frozen.json").read_text()):
        raise SystemExit("D5 frozen contract mismatch")

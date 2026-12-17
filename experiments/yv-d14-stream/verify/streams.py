"""Linux executable tests. No converter code: drive only the built CLIs/probe."""
import argparse
import array
import collections
import csv
import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
import runpy
import select
import shutil
import subprocess as sp
import tempfile
import termios
import time

TIMEOUT = 10
WRITE = b"error: write\n"
GOOD = b'{"x":"ok"}\n'
HEAD = b"x\r\nok\r\n"
MAX = "--max-record-bytes"
ORACLE = "52be1a0853fafdd26e0587b904766bddbc5547f3bcf396966c13a42335a00e0d"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(label, actual, wanted):
    if actual != wanted:
        def brief(x):
            return (x[:96], len(x), sha(x)) if isinstance(x, bytes) else x
        raise AssertionError((label, brief(actual), brief(wanted)))


@contextmanager
def child(argv, tmp, *, source=sp.PIPE, sink=sp.PIPE):
    with sp.Popen(argv, stdin=source, stdout=sink, stderr=sp.PIPE, cwd=tmp, bufsize=0) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()


def read_exact(label, proc, expected):
    data = b""
    while len(data) < len(expected):
        if not select.select([proc.stdout], [], [], TIMEOUT)[0]:
            raise TimeoutError((label, "no progress before EOF", len(data)))
        more = proc.stdout.read(len(expected) - len(data))
        if not more:
            break
        data += more
    check(label, data, expected)


def fragment(proc, part, *, final_exit=None):
    # The next write cannot be coalesced with this one by a single read.
    # Wait for an actually drained pipe, not a fixed inter-write delay.
    check("short write in fixture", proc.stdin.write(part), len(part))
    count = array.array("i", [0])
    deadline = time.monotonic() + TIMEOUT
    while True:
        fcntl.ioctl(proc.stdin, termios.FIONREAD, count, True)
        if not count[0]:
            return
        if time.monotonic() > deadline:
            raise TimeoutError(("producer blocked", part, count[0], proc.returncode))
        status = proc.poll()
        if status is not None:
            # The child can drain the final fragment and exit *between*
            # FIONREAD and poll. Never infer consumption from exit alone.
            fcntl.ioctl(proc.stdin, termios.FIONREAD, count, True)
            if count[0]:
                raise TimeoutError(("producer blocked", part, count[0], status))
            check("unexpected fragment exit", status, final_exit)
            return
        time.sleep(0.001)


def exercise(binary, reverse, probe, oracle, tmp, baseline=None):
    results = []

    def record(name, data, rc, out, err, **details):
        results.append(dict(case=name, input_sha256=sha(data), exit=rc,
                            output_sha256=None if out is None else sha(out),
                            stderr=err.decode(), **details))

    def verify(name, data, got, expected, **details):
        for key, actual, wanted in zip(("exit", "stdout", "stderr"), got, expected, strict=True):
            check((name, key), actual, wanted)
        record(name, data, *got, **details)

    def run(name, data, expected, argv=("-",), *, exe=binary, source=None, sink=sp.PIPE):
        options = {"input": data} if source is None else {"stdin": source}
        p = sp.run([exe, *argv], stdout=sink, stderr=sp.PIPE, cwd=tmp, timeout=TIMEOUT, **options)
        verify(name, data, (p.returncode, p.stdout, p.stderr), expected, argv=argv)

    # Reuse the unmodified D13 byte oracle, including its negative offsets and
    # expected prefix. Run the same source bytes via '-' with a real pipe.
    check("D13 oracle", sha(oracle.read_bytes()), ORACLE)
    old = runpy.run_path(str(oracle))
    csv.field_size_limit(2 << 20)
    for name, data in old["successes"]():
        run("stdin/" + name, data, (0, old["oracle"](data), b""))
    for name, data, code, offset, prefix, args in old["failures"]():
        run("stdin/" + name, data, (3, prefix, f"error: byte {offset} {code}\n".encode()), (*args, "-"))

    # Replay D13 file-mode fixtures, including read/usage errors and EPIPE.
    def file_cases(exe, sub):
        folder = tmp / sub
        folder.mkdir()
        return old["exercise"](exe, reverse, folder)["cases"]
    files = file_cases(binary, "current")
    if baseline:
        check("file witnesses differ", files, file_cases(baseline, "base"))

    (tmp / "-").write_bytes(b"x\nfile")
    run("dash/stdin", HEAD, (0, GOOD, b""))
    run("dash/after-option", HEAD, (0, GOOD, b""), (MAX, "2", "-"))
    for args in (("--", "-"), (MAX, "4", "--", "-")):
        run("dash/literal-" + str(len(args)), HEAD, (0, b'{"x":"file"}\n', b""), args)

    # Each byte is a separate read: this splits a quoted CRLF, doubled
    # quotes, terminator, BOM, and 2/3/4-byte scalars at every boundary.
    text = 'x\r\nok\r\n"é雪🦀""z\r\nt"\r\nlast'.encode()
    for name, data, expected in [
        ("valid", text, (0, old["oracle"](text), b"")),
        ("truncated", HEAD + b'"a\xf0\x9f\x98', (3, GOOD, b"error: byte 9 utf8\n")),
        ("bad-suffix", HEAD + b"\xe2(", (3, GOOD, b"error: byte 7 utf8\n")),
        ("surrogate", HEAD + b"\xed\xa0", (3, GOOD, b"error: byte 7 utf8\n")),
        ("bom", b"\xef\xbb\xbf", (3, b"", b"error: byte 0 bom\n")),
        ("bare-cr", HEAD + b"good\r", (3, GOOD, b"error: byte 11 bare-cr\n")),
        ("unclosed", HEAD + b'"a""', (3, GOOD, b"error: byte 11 unclosed-quote\n")),
    ]:
        path = tmp / "splits.csv"
        path.write_bytes(data)
        for exe, tag in ((binary, "file"), (baseline, "base")):
            if exe:
                run(tag + "/" + name, data, expected, (path.name,), exe=exe, source=sp.DEVNULL)
        with child([binary, "-"], tmp) as p:
            for i in range(len(data)):
                fragment(p, data[i:i + 1], final_exit=expected[0] if i + 1 == len(data) else None)
            out, err = p.communicate(timeout=TIMEOUT)
            verify("bytewise/" + name, data, (p.returncode, out, err), expected, fragments=len(data))

    # The producer deliberately waits for a small completed row while a
    # partial next row / scalar is pending, then continues without closing.
    for name, last, tail in [("row", b"", b"next"), ("crlf", b"next\r", b"\n"),
                             ("quote", b'"a"', b'"z"'), ("utf8", b"\xf0\x9f", b"\xa6\x80")]:
        with child([binary, "-"], tmp) as p:
            fragment(p, HEAD + last)
            read_exact(name, p, GOOD)
            check(name + " premature EOF", p.poll(), None)
            out, err = p.communicate(tail, timeout=TIMEOUT)
            data = HEAD + last + tail
            verify("paused/" + name, data, (p.returncode, GOOD + out, err),
                   (0, old["oracle"](data), b""), before_eof=len(GOOD))

    # Failure must not need another read or EOF after a definitive error.
    for name, tail, err in [("limit", b"abcd", b"error: byte 10 record-too-large\n"),
                            ("bad-byte", b"\xff", b"error: byte 7 utf8\n"),
                            ("bad-continuation", b"\xf0\x9f(", b"error: byte 7 utf8\n"),
                            ("surrogate", b"\xed\xa0", b"error: byte 7 utf8\n"),
                            ("after-quote", b'"a"b', b"error: byte 10 after-quote\n")]:
        with child([binary, MAX, "3" if name == "limit" else "9", "-"], tmp) as p:
            data = HEAD + tail
            fragment(p, data, final_exit=3)
            verify("early/" + name, data, (p.wait(TIMEOUT), p.stdout.read(), p.stderr.read()),
                   (3, GOOD, err), stdin_open=True)

    # Force a real EAGAIN after valid bytes and EISDIR at offset 0.
    for name, tail in (("late", b"pending"), ("pending-utf8", b"\xf0\x9f")):
        rd, wr = os.pipe()
        with os.fdopen(rd, "rb") as src, os.fdopen(wr, "wb", buffering=0) as writer:
            os.set_blocking(rd, False)
            data = HEAD + tail
            writer.write(data)
            run("read/" + name, data, (1, GOOD, f"error: read byte {len(data)}\n".encode()), source=src)
    directory = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY)
    try:
        run("read/directory", b"", (1, b"", b"error: read byte 0\n"), source=directory)
    finally:
        os.close(directory)
    with open("/dev/full", "wb") as full:
        run("write/ENOSPC", HEAD, (1, None, WRITE), sink=full)
        run("write/precedence", HEAD + b"\xff", (1, None, WRITE), sink=full)
    with child([binary, "-"], tmp) as p:
        fragment(p, HEAD)
        read_exact("EPIPE first", p, GOOD)
        p.stdout.close()
        fragment(p, b"later\n", final_exit=1)
        verify("write/EPIPE", HEAD + b"later\n", (p.wait(TIMEOUT), GOOD, p.stderr.read()),
               (1, GOOD, WRITE), stdin_open=True)

    # Both orders use an actual kernel pipe, not intermediate files.
    data = 'id,msg\n007,"a,b"\n8,"line\r\n雪""z"\n9,\n'.encode()
    nd = old["oracle"](data)
    fwd, rev = [binary, "-"], [reverse, "--fields", "id,msg", "-"]
    for name, first, second, original in [("csv", fwd, rev, data), ("ndjson", rev, fwd, nd)]:
        with child(first, tmp) as a, child(second, tmp, source=a.stdout) as b:
            a.stdout.close()
            a.stdin.write(original)
            a.stdin.close()
            out, err = b.communicate(timeout=TIMEOUT)
            check(name + " upstream exit", a.wait(TIMEOUT), 0)
            check(name + " upstream stderr", a.stderr.read(), b"")
            verify("pipeline/" + name, original, (b.returncode, out, err), (0, original, b""),
                   upstream_exit=a.returncode)

    # Backpressure keeps the native CLI alive after one large output row.
    # Rename and replace its input while the original still has unread data.
    path = tmp / "active.csv"
    data = b"x\n" + b"a" * 131072 + b"\n" + b"b" * 131072 + b"\nold\n"
    path.write_bytes(data)
    with child([binary, path], tmp) as p:
        read_exact("first output", p, b"{")
        proc = Path("/proc") / str(p.pid)
        active = [fd for fd in (proc / "fd").iterdir() if os.path.samefile(fd, path)]
        check("CLI live descriptor", len(active), 1)
        pos = int((proc / "fdinfo" / active[0].name).read_text().split("pos:")[1].split()[0])
        check("CLI still streaming", 0 < pos < len(data), True)
        path.rename(tmp / "saved.csv")
        path.write_bytes(b"x\nreplacement\n")
        out, err = p.communicate(timeout=TIMEOUT)
        verify("path/replaced", data, (p.returncode, b"{" + out, err),
               (0, old["oracle"](data), b""), at_byte=pos, total=len(data))

    # Inspect a live owner on either side of its return. A process-exit
    # cleanup would mask a leaked descriptor; the process stays alive here.
    path = tmp / "held"
    path.write_bytes(b"original")
    with child([probe, path], tmp) as p:
        proc = Path("/proc") / str(p.pid)
        read_exact("hold", p, b"open\n")
        def matches():
            return [fd for fd in (proc / "fd").iterdir() if os.path.samefile(fd, path)]
        active = matches()
        check("file owner", len(active), 1)
        flags = (proc / "fdinfo" / active[0].name).read_text().split("flags:")[1].split()[0]
        check("close on exec", bool(int(flags, 8) & os.O_CLOEXEC), True)
        renamed = tmp / "old"
        path.rename(renamed)
        path.write_bytes(b"replacement")
        path = renamed
        fragment(p, b"a")
        read_exact("drop", p, b"dropped\n")
        check("owner leaked", matches(), [])
        check("stdin dropped", os.path.samefile(proc / "fd/0", p.stdin.fileno()), True)
        out, err = p.communicate(b"bcd", timeout=TIMEOUT)
        verify("lifetime", b"abcd", (p.returncode, out, err), (0, b"", b""),
               open_flags_octal=flags, owned_fds_before=1, owned_fds_after=0, stdin_alive=True)

    return dict(schema="yv-d14-stream/1", passed=len(files) + len(results),
                d13_file_equal=len(files) if baseline else None, d13_oracle_sha256=ORACLE,
                executables={x.name: sha(x.read_bytes()) for x in [binary, reverse, probe]},
                baseline_sha256=sha(baseline.read_bytes()) if baseline else None,
                groups=collections.Counter(row["case"].split("/")[0] for row in results),
                d13_file_cases=files, cases=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("binary", "reverse", "probe"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--baseline", type=Path, help="optional D13 csv-to-ndjson binary")
    parser.add_argument("--oracle", type=Path,
                        default=Path(__file__).resolve().parents[3] / "examples/csv-to-ndjson/check.py")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="d14-streams-") as folder:
        if shutil.disk_usage(folder).free < 3_000_000_000 + (16 << 20):
            raise SystemExit("insufficient scratch space")
        print(json.dumps(exercise(args.binary.resolve(), args.reverse.resolve(), args.probe.resolve(),
                                  args.oracle.resolve(), Path(folder),
                                  args.baseline.resolve() if args.baseline else None),
                         indent=2))

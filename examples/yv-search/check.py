"""Black-box checks for a built yv-search, including bounded shutdown on I/O errors."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

USAGE = b"usage: yv-search [--count] [--jobs N] [--] PATTERN PATH\n"
WRITE = b"error: write\n"


def exercise(binary, root):
    passed = 0

    def check(args, code, out=b"", err=b"", *, target=subprocess.PIPE):
        nonlocal passed
        p = subprocess.run([binary, *args], cwd=root, timeout=30, stdin=subprocess.DEVNULL,
                           stdout=target, stderr=subprocess.PIPE)
        for label, got, want in (("status", p.returncode, code), ("stdout", p.stdout, out),
                                 ("stderr", p.stderr, err)):
            if got != want:
                def brief(x):
                    return (len(x), x[:120]) if isinstance(x, bytes) else x
                raise AssertionError((args, label, brief(got), brief(want)))
        passed += 1

    for flag in ("--help", "-h"):
        check([flag], 0, USAGE)
    for args in ([], ["x"], ["", "."], ["x", ""], ["x", ".", "extra"], ["--help", "."],
                 ["-x", "."], ["--jobs"], ["--jobs", "4", "x"], ["--count", "-c", "x", "."],
                 ["--jobs", "1", "-j", "4", "x", "."], ["x", ".", "--count"]):
        check(args, 2, err=USAGE)
    for bad in ("", "0", "-1", "+1", "17", " 2", "4x", "999999999999999999999"):
        check(["-j", bad, "x", "."], 2, err=USAGE)

    tree = root / "tree"
    tree.mkdir()
    # Creation order != sibling order != flat path order ("a.txt" vs "a/b").
    (tree / "雪").write_text("hit雪", encoding="utf-8")
    (tree / "z z").write_bytes(b"hit\r")
    (tree / "empty").touch()
    (tree / "a.txt").write_bytes(b"HIT\nhit hit\r\n\nhit")
    (tree / "a").mkdir()
    (tree / "a" / "b").write_bytes(b"\r\n-x hi.t hit\n")
    if os.name == "posix":
        (tree / "a" / "cycle").symlink_to("..")
        (tree / "copy").symlink_to("a.txt")
        (tree / "broken").symlink_to("absent")
        os.mkfifo(tree / "pipe")
        check(["hit", "tree/copy"], 1)
    hits = ("tree/a/b:2:-x hi.t hit\ntree/a.txt:2:hit hit\ntree/a.txt:4:hit\n"
            "tree/z z:1:hit\r\ntree/雪:1:hit雪\n").encode()
    counts = "tree/a/b:1\ntree/a.txt:2\ntree/empty:0\ntree/z z:1\ntree/雪:1\n".encode()
    check(["hit", "tree"], 0, hits)
    check(["--", "-x", "tree"], 0, b"tree/a/b:2:-x hi.t hit\n")
    check(["hi.t", "tree"], 0, b"tree/a/b:2:-x hi.t hit\n")
    check(["雪", "tree"], 0, "tree/雪:1:hit雪\n".encode())
    check(["-j", "002", "-c", "hit", "tree/"], 0, counts)
    check(["--count", "miss", "tree/a.txt"], 1, b"tree/a.txt:0\n")
    check(["hit", "tree/empty"], 1)
    for n in ("1", "2", "4", "16"):
        check(["--jobs", n, "hit", "tree"], 0, hits)
        check(["--count", "--jobs", n, "hit", "tree"], 0, counts)
        check(["-j", n, "miss", "tree"], 1)
        check(["-j", n, "x", "missing"], 2, err=b"error: walk: missing\n")

    mixed = root / "mixed"
    mixed.mkdir()
    (mixed / "a").write_bytes(b"hit\n")
    (mixed / "c").write_bytes(b"hit hit")
    bad = mixed / "b"
    good = b"mixed/a:1\nmixed/c:1\n"
    for data, kind in ((b"hit\x00", "binary"), (b"\xff", "utf8"),
                       (b"hit\n" + b"x" * (8 * 1024 * 1024 + 1), "line-too-long")):
        bad.write_bytes(data)
        for n in ("1", "4"):
            check(["-c", "-j", n, "hit", "mixed"], 2, good, f"error: {kind}: mixed/b\n".encode())
    # A record before a format error stays visible. Diagnostics follow path
    # order even if the later, smaller file fails in another worker first.
    bad.write_bytes(b"hit\n" + b"x" * 65536 + b"\xff")
    (mixed / "d").write_bytes(b"\0")
    for n in ("1", "2", "4"):
        check(["-j", n, "hit", "mixed"], 2,
              b"mixed/a:1:hit\nmixed/b:1:hit\nmixed/c:1:hit hit\n",
              b"error: utf8: mixed/b\nerror: binary: mixed/d\n")
    (mixed / "d").unlink()
    bad.unlink()
    if os.name == "posix":
        for name in ("bad\nname", "bad\rname"):
            (mixed / name).write_bytes(b"hit")
            check(["-c", "-j", "2", "hit", "mixed"], 2, good, b"error: path contains newline\n")
            (mixed / name).unlink()
        if os.geteuid() != 0:
            bad.write_bytes(b"hit")
            bad.chmod(0)
            try:
                check(["-c", "-j", "4", "hit", "mixed"], 2, good, b"error: read: mixed/b\n")
            finally:
                bad.chmod(0o600)
                bad.unlink()
            bad.mkdir()
            bad.chmod(0)
            try:
                check(["-c", "-j", "4", "hit", "mixed"], 2, good, b"error: walk: mixed/b\n")
            finally:
                bad.chmod(0o700)

    # Split a multibyte scalar across 64 KiB, then put CRLF just past 8 MiB.
    line = b"x" * 65535 + "雪!".encode()
    (root / "long").write_bytes(line + b"\n" + b"y" * (8 * 1024 * 1024 - 3) + b"hit\r\n")
    check(["-j", "4", "x雪!", "long"], 0, b"long:1:" + line + b"\n")
    check(["-c", "hit", "long"], 0, b"long:1\n")

    if os.name == "posix":
        import select

        # More queued hits than can fit in a pipe. A failed sink must not strand senders.
        many = root / "many"
        many.mkdir()
        for num in range(12):
            (many / str(num)).write_bytes(b"hit\n" * 16384)
        for n in ("1", "4"):
            args = ["-j", n, "hit", "many"]
            reader, writer = os.pipe()
            os.close(reader)
            with os.fdopen(writer, "wb") as sink:
                check(args, 2, None, WRITE, target=sink)
            # Close the reader *after* receiving the first row, while further
            # jobs and records are still in flight.
            with subprocess.Popen([binary, *args], cwd=root, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                try:
                    if not select.select([p.stdout], [], [], 30)[0]:
                        raise AssertionError(("no first hit", args))
                    first = b"many/0:1:hit\n"
                    got = os.read(p.stdout.fileno(), len(first))
                    p.stdout.close()
                    _, err = p.communicate(timeout=30)
                    if (got, p.returncode, err) != (first, 2, WRITE):
                        raise AssertionError(("late EPIPE", args, got, p.returncode, err))
                    passed += 1
                finally:
                    if p.poll() is None:
                        p.kill()
            if Path("/dev/full").exists():
                with open("/dev/full", "wb") as sink:
                    check(args, 2, None, WRITE, target=sink)
    return passed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    exe = parser.parse_args().binary.resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        print(f"yv-search: {exercise(exe, Path(temp))} checks passed")

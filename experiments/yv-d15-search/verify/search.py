"""Independent, test-only Linux oracle for the single-open yv-search migration."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BLOCK, LIMIT = 65536, 8 << 20
JOBS = ((), ("-j", "1"), ("-j", "4"))
PINS = {
    "examples/yv-search/check.py": "cb6578fe002130568cec17ff955dec92301d9a4da6c11d317059eb0c54706faf",
    "benchmarks/yv-d3/fixtures.py": "2cfffa4a80bbfe1da98def749e26ff99a20e43b72055e0e9506a8b8a113df043",
    "benchmarks/yv-d3/golden.json": "c7a0ec46f46e3652582a96844eca52fb5d096807de7e12fab81a0d2afcf0fd75",
    "benchmarks/yv-d3/verify.py": "1fa5d4e49b3910f4e4809706bf5134030bcd1345b8febf446de5bca5be7cc920",
}


def require(test, *evidence):
    if not test:
        raise AssertionError(evidence)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def summary(code, out, err):
    return dict(exit=code, stdout_bytes=len(out), stdout_sha256=sha256(out).hexdigest(),
                stderr=err.decode())


def check(name, got, want):
    require(got == want, name, summary(*got), summary(*want), got[1][:100], got[2][:100])
    return summary(*got)


def execute(exe, args, wd):
    p = sp.run([exe, *args], cwd=wd, stdin=sp.DEVNULL, capture_output=True, timeout=30)
    return p.returncode, p.stdout, p.stderr


def cli_cases():
    # Explicit complete lines only: a malformed partial last row never escapes.
    yield "empty", b"", "hit", [], None
    bom = "\ufeffhit".encode()
    yield "bom", bom + b"\nHIT\r\nhit\r", "hit", [(1, bom), (3, b"hit\r")], None
    for char in ("é", "雪", "🌈"):
        for cut in range(1, len(char.encode())):
            head = b"a" * (BLOCK - cut) + char.encode() + b"hit"
            yield f"split-{ord(char)}-{cut}", head + b"\r\n", char + "hit", [(1, head)], None
    yield "crlf", b"x" * (BLOCK-1) + b"\r\n\r\r\n\r", "\r", [(2, b"\r"), (3, b"\r")], None
    yield "needle", b"x" * (BLOCK-1) + b"hit", "hit", [(1, b"x" * (BLOCK-1) + b"hit")], None
    start, row = b"hit\n", [(1, b"hit")]
    for name, tail, kind in [
        ("nul-invalid", b"hit\0\xff", "binary"),
        ("invalid-nul", b"hit\xff\0", "utf8"),
        ("nul-next", b"hit\x00\n", "binary"),
        ("truncated", b"\xf0\x9f\x8c", "utf8"),
        ("overlong-utf8", b"\xe0\x80\x80", "utf8"),
        ("surrogate", b"\xed\xa0\x80\n", "utf8"),
        ("invalid-continuation", b"\xe2\x82a\n", "utf8"),
    ]:
        yield name, start + b"p" * (BLOCK-5) + tail, "hit", row, kind
    # A CR at the very end of a block, after exactly LIMIT bytes.
    pending = start + b"x" * (BLOCK-6) + b"\n" + b"y" * LIMIT + b"\r"
    require(len(pending) % BLOCK == 0)
    yield "pending-crlf", pending + b"\nhit", "hit", row + [(4, b"hit")], None
    for name, tail, kind in [
        ("over-at-eof", b"", "line-too-long"),
        ("over-continuation", b"x\n", "line-too-long"),
        ("pending-nul", b"x\0", "binary"),
        ("pending-invalid", b"\xff", "utf8"),
    ]:
        yield name, pending + tail, "hit", row, kind
    # Legacy order: NUL dominates length within one validated segment, not
    # in a later segment. These are compatibility cases, not a new policy.
    for name, n, kind in [("nul-same", LIMIT+1, "binary"), ("nul-next-block", LIMIT+BLOCK, "line-too-long")]:
        yield name, start + b"x" * n + b"\0\n", "hit", row, kind


def fixtures():
    for name, data, needle, hits, kind in cli_cases():
        err = f"error: {kind}: sample\n".encode() if kind else b""
        code = 2 if kind else int(not hits)
        rows = b"".join(f"sample:{n}:".encode() + line + b"\n" for n, line in hits)
        count = b"" if kind else f"sample:{len(hits)}\n".encode()
        yield name, data, needle, (code, rows, err), (code, count, err)


def probes():
    for k, bad in enumerate((b"", b"\xff", b"\x80", b"\xc0\x80", b"\xe2\x82",
                             b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xf0\x9f\x8cP")):
        for n in (4, 5, 7):
            yield f"short-{k}-{n}", "🌈é雪\x00".encode() + bad, n
        for n in (BLOCK-1, BLOCK):
            for cut in (0, 1, 2, 3):
                prefix = b"x" * (n-2) + "🌈".encode() + b"a" * (n-cut)
                yield f"late-{k}-{n}-{cut}", prefix + bad, n
    yield "bad-first", b"\xffhit\n", BLOCK
    yield "empty", b"", BLOCK


def offsets(exe, wd):
    results = {}
    for name, data, n in probes():
        (wd / "sample").write_bytes(data)
        try:
            data.decode("utf-8", "strict")
            expected = (0, data, b"")
        except UnicodeDecodeError as e:
            expected = (2, data[:e.start], f"utf8:{e.start}\n".encode())
        for mode in ("positional", "streaming"):
            actual = execute(exe, (mode, "sample", str(n)), wd)
            witness = check((name, mode), actual, expected)
        results[name] = dict(bytes=len(data), sha256=sha256(data).hexdigest(), limit=n, **witness)
    (wd / "alias").symlink_to("sample")
    os.mkfifo(wd / "fifo")
    for path in ("alias", "fifo", ".", "/dev/null"):
        for mode in ("positional", "streaming"):
            actual = execute(exe, (mode, path, str(BLOCK)), wd)
            witness = check((path, mode), actual, (3, b"", b""))
        results["refuse-" + path] = witness
    return results


def stable(exe, wd):
    results = {}
    for name, data, needle, rows, count in fixtures():
        (wd / "sample").write_bytes(data)
        result = dict(bytes=len(data), sha256=sha256(data).hexdigest(), needle=needle)
        for mode, options, expected in (("rows", (), rows), ("count", ("-c",), count)):
            for jobs in JOBS:
                actual = execute(exe, (*jobs, *options, needle, "sample"), wd)
                result[mode] = check((exe, name, jobs, mode), actual, expected)
        results[name] = result
    return results


def inode(path):
    st = path.stat()
    return st.st_dev, st.st_ino


def inspect_blocked(p, files, threads, active):
    """Observe only known test-file inodes, including those no longer named."""
    proc = Path("/proc") / str(p.pid)
    want = {name: [BLOCK] for name in active}
    end = time.monotonic() + 5
    streak = 0
    while True:
        require(p.poll() is None, "unexpected exit under backpressure", p.returncode)
        tasks = len(list((proc / "task").iterdir()))
        positions = {}
        for fd in (proc / "fd").iterdir():
            try:
                key = files.get(inode(fd))
                if key is not None:
                    info = (proc / "fdinfo" / fd.name).read_text()
                    flags = int(info.split("flags:")[1].split()[0], 8)
                    require(flags & os.O_CLOEXEC, "missing CLOEXEC", key)
                    positions.setdefault(key, []).append(int(info.split("pos:")[1].split()[0]))
            except FileNotFoundError:
                continue  # transient opens by the positional reader
        streak = streak + 1 if (tasks, positions) == (threads, want) else 0
        if streak >= 2:
            return {"threads": tasks, "input_positions": positions}
        require(time.monotonic() < end, "blocked state", threads, want, tasks, positions)
        time.sleep(.025)


LINE = b"hit" + b"." * 252 + b"\n"
HEAD = LINE * 256
require(len(HEAD) == BLOCK)


def head_rows(path):
    return b"".join(f"{path}:{n}:".encode() + LINE for n in range(1, 257))


def interrupted(exe, wd, jobs, candidate, kind):
    # A full 4 KiB pipe stalls inside the first block, including the parallel
    # path with a one-record channel per file. No sleeps decide the rename.
    files, active = {}, []

    def put(name, contents):
        (wd / name).write_bytes(contents)
        files[inode(wd / name)] = name

    threads = 5 if jobs == ("-j", "4") else 1
    if kind.startswith("window"):
        root = "tree"
        (wd / root).mkdir()
        for n in reversed(range(4)):
            put(f"tree/{n}", HEAD + b"no\n")
        for n, data in enumerate([b"hit never", b"hit\n\xff", b"\0", b"hit last"], 4):
            put(f"tree/{n}", data)
        active = [f"tree/{i}" for i in range(4)] if candidate else []
        rows = b"".join(head_rows(f"tree/{n}") for n in range(4))
        expected = (2, rows + b"tree/5:1:hit\ntree/7:1:hit last\n",
                    b"error: read: tree/4\nerror: utf8: tree/5\nerror: binary: tree/6\n")
    else:
        root = "one"
        if kind == "eof":
            final = b"hit" + b"q" * (8 * BLOCK)
            put(root, final)
            expected = (0, b"one:1:" + final + b"\n", b"")
        else:
            put(root, HEAD + b"hit original")
            active = [root] if candidate else []
            if kind == "rename":
                put("next", HEAD + b"hit replacement")
                tail = b"hit original" if candidate else b"hit replacement"
                expected = (0, head_rows(root) + b"one:257:" + tail + b"\n", b"")
            else:
                require(kind == "break")
                expected = (2, head_rows(root)[:4096], b"error: write\n")
    with sp.Popen([exe, *jobs, "hit", root], cwd=wd, stdin=sp.DEVNULL, stdout=sp.PIPE,
                  stderr=sp.PIPE, bufsize=0, pipesize=4096) as p:
        try:
            require(select.select([p.stdout], [], [], 15)[0], "no output", exe, kind)
            before = inspect_blocked(p, files, threads, active)
            if kind == "rename":
                os.replace(wd / "next", wd / root)
            if kind.startswith("window"):
                # Job 5 was classified before draining job 1, not yet opened.
                # Refuse the substituted final symlink / FIFO without blocking.
                late = wd / "tree/4"
                late.unlink()
                if kind == "window-link":
                    late.symlink_to("7")
                else:
                    os.mkfifo(late)
            after = inspect_blocked(p, files, threads, active)
            if kind == "break":
                out = b""
                while len(out) < 4096:
                    require(select.select([p.stdout], [], [], 10)[0], "no progress")
                    data = os.read(p.stdout.fileno(), 4096-len(out))
                    require(data, "short prefix")
                    out += data
                p.stdout.close()
                _, err = p.communicate(timeout=30)
            else:
                out, err = p.communicate(timeout=30)
            actual = check((exe, kind, jobs), (p.returncode, out, err), expected)
            return dict(before=before, after=after, result=actual)
        finally:
            if p.poll() is None:
                p.kill()


def blocked(exe, wd, candidate):
    results = {}
    for jobs in JOBS:
        for kind in ["rename", "break", "eof"] + (["window-link", "window-fifo"] if jobs[-1:] == ("4",) else []):
            label = f"{kind}-{jobs[-1] if jobs else 'default'}"
            folder = wd / label
            folder.mkdir()
            results[label] = interrupted(exe, folder, jobs, candidate, kind)
    return results


def original(exe, wd, limited):
    env = dict(os.environ, TMPDIR=str(wd))
    cli = sp.check_output([sys.executable, "-B", ROOT / "examples/yv-search/check.py", exe],
                          env=env, timeout=180).decode().strip()
    report = wd / "d3.json"
    cmd = [sys.executable, "-B", ROOT / "benchmarks/yv-d3/verify.py", "check", exe, "-o", report]
    msg = sp.check_output(cmd + (["--limited"] if limited else []), env=env, timeout=300)
    d3 = json.loads(report.read_bytes())
    require(len(d3["passed"]) == 113 + 4*limited and d3["binary"] == digest(exe), msg)
    return {"cli": cli, "d3": d3}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "probe", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--limited", action="store_true", help="additional D3 address-space caps (not ASan)")
    args = parser.parse_args()
    require(os.geteuid() != 0 and sys.platform == "linux", "run non-root on Linux with procfs")
    require(not args.output.exists(), "refuse to overwrite report")
    require({name: digest(ROOT / name) for name in PINS} == PINS, "D3 oracle changed")
    bins = dict(baseline=args.baseline.resolve(), candidate=args.candidate.resolve(), probe=args.probe.resolve())
    report = dict(pins=PINS, jobs=JOBS, verifier=digest(Path(__file__)), adapter=digest(HERE / "offset.yv"),
                  binaries={k: digest(v) for k, v in bins.items()},
                  sanitizer={k: os.getenv(k) for k in ("ASAN_OPTIONS", "UBSAN_OPTIONS")})
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as tmp:
        folder = Path(tmp)
        report["offsets"] = offsets(bins["probe"], folder)
        for arm in ("baseline", "candidate"):
            wd, exe = folder / arm, bins[arm]
            wd.mkdir()
            tests = original(exe, wd, args.limited)
            tests["stable"] = stable(exe, wd)
            tests["blocked"] = blocked(exe, wd, arm == "candidate")
            report[arm] = tests
            print(arm, tests["cli"], "D3", len(tests["d3"]["passed"]), "cases",
                  len(tests["stable"])*len(JOBS)*2, "blocked", len(tests["blocked"]), flush=True)
    require(report["baseline"]["stable"] == report["candidate"]["stable"], "different stable-file output")
    for name, old in report["baseline"]["blocked"].items():
        same = old["result"] == report["candidate"]["blocked"][name]["result"]
        require(same == (not name.startswith("rename")), "incorrect pathname semantics", name)
    require(report["binaries"] == {k: digest(v) for k, v in bins.items()}, "binary changed")
    with args.output.open("x") as f:
        json.dump(report, f, indent=2, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    print(len(report["offsets"])*2, "direct API invocations")


if __name__ == "__main__":
    main()

"""Linux D8 CLI gate. Always use the D7 oracles, not the candidate's tests."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
APPS = ("ndjson-to-csv", "loopback-json")
SOURCE = ("8ee2503024bbe9033d56775620d517626dead2b19fadb80aba78de8bb150a765",
          "0e7036d74b41890854878ddb36dfc9c6904405df8c292c83ec91d5b5a72f3c6d")
CHECK = ("fbc19b4b6e1b14976137aa24fa6f3e79b588c9950ea13a85cf67e406313fcab0",
         "323f312110f0fcfa619acfdc17e20a6169f9f1f5d1168120f4d12f4f9380d901")
WRITE = b"error: write\n"
MISSING = b"error: field not found\n"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def expect(got, wanted, label):
    if got != wanted:
        raise AssertionError((label, got, wanted))


def case(exe, args, data, expected, *, out=None, setup=None):
    p = sp.run([exe, *args], input=data, stdout=out or sp.PIPE, stderr=sp.PIPE,
               timeout=15, preexec_fn=setup)
    stdout = p.stdout
    if out and out.seekable() and out.readable():
        out.seek(0)
        stdout = out.read()
    expect((p.returncode, stdout, p.stderr), expected, (exe, args, data[:64]))


def supplemental(csv, loop):
    one = ("--fields", "x", "-")
    skip = ("--skip-invalid", *one)
    pair = ("--fields", "x,y", "-")
    broken = b'{"x":0}\r\n{"x":3,"nested":{"z":[1,]}}\r\n\xff'
    # The malformed unselected value wins over the later UTF-8 error, unless skipped.
    case(csv, one, broken, (3, b"x\n0\n", b"error: line 2 byte 24\n"))
    case(csv, skip, broken, (1, b"x\n0\n", b"error: read\n"))
    case(csv, one, b'{"x":{"x":[2,]}}', (3, b"x\n", b"error: line 1 byte 13\n"))
    case(csv, one, b'{"x":5,"q":{"a":"\\uDC00"}}', (3, b"x\n", b"error: line 1 byte 17\n"))
    case(csv, ("-h",), b"\xff",
         (2, b"", b"usage: ndjson-to-csv [--skip-invalid] --fields NAME[,NAME...] -\n"))
    case(loop, ("--help", "name"), b"", (2, b"", b"usage: loopback-json [FIELD]\n"))
    with open("/dev/full", "wb") as full:
        for exe, args in [(csv, one), (csv, ("--help",)), (loop, ("--help",))]:
            case(exe, args, b"\xff", (1, None, WRITE), out=full)
        case(loop, ("missing",), b"", (1, None, MISSING), out=full)
    for exe in (csv, loop):
        rd, wr = os.pipe()
        os.close(rd)
        with os.fdopen(wr, "wb") as pipe:
            case(exe, ("--help",), b"", (1, None, WRITE), out=pipe)

    # Accept an exact, partial prefix then deny further writes. Include a split UTF-8 codepoint.
    for exe, args, prefix in [(csv, pair, b"x,"), (csv, pair, b"x,y\nab"),
                              (csv, ("--help",), b"usage"), (loop, ("--help",), b"usage:"),
                              (loop, (), "你好".encode()[:5])]:
        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (len(prefix), len(prefix)))
        with tempfile.TemporaryFile() as stream:
            case(exe, args, b'{"x":"abc"}', (1, prefix, WRITE), out=stream, setup=limit)

    # Dynamic loader can open its libraries; listener can open, but no room for a client.
    case(loop, (), b"", (1, b"", b"error: http Io (offset=0 os=24)\n"),
         setup=lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (4, 4)))
    print("18 supplemental CLI cases passed (5 partial writes, EMFILE, errors in order)")


def lifetime(compiler, tree):
    # Pin primary ranges and categories, not incidental diagnostic text or new notes.
    for name, code, token, start in [
        ("result_try_outside", "E0001", b"try", 62),
        ("result_try_error_type", "E0001", b"try", 96),
        ("result_borrowed_try", "E0401", b"value", 71),
        ("result_use_after_try", "E0402", b"result", 169),
        ("owned_view_return_local", "E0303", b"[", 100),
    ]:
        source = tree / "selfhost/tests/reject" / (name + ".yv")
        p = sp.run([compiler, "check", source, "--json"], capture_output=True, timeout=20)
        expect((p.returncode, p.stderr), (1, b""), name)
        result = json.loads(p.stdout)
        expect((result["source_sha256"], result["error_count"]), (digest(source), 1), name)
        diag = result["diagnostics"][0]
        pos = diag["primary"]
        expect((diag["severity"], diag["code"], pos["file"], pos["start"], pos["end"]),
               ("ERROR", code, str(source), start, start + len(token)), name)
        expect(source.read_bytes()[start:pos["end"]], token, name)
    print("5 negative diagnostics passed (category, file, byte range)")


def sanitized(compiler, tree, scratch):
    def build(src):
        binary = scratch / src.stem
        c = binary.with_suffix(".c")
        sp.run([compiler, "emit-c", src, "-o", c], check=True, timeout=30)
        sp.run(["gcc", "-std=c17", "-pthread", "-O1", "-g", "-fno-omit-frame-pointer",
                "-fno-pie", "-no-pie", "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK",
                "-I", tree / "compiler/runtime", c, "-o", binary, "-lm"], check=True, timeout=120)
        return binary

    os.environ.update(ASAN_OPTIONS="detect_leaks=0:halt_on_error=1",
                      UBSAN_OPTIONS="halt_on_error=1", YAVO_ALLOC_CHECK="1")
    case(build(HERE / "lifetimes.yv"), (), b"", (0, b"""drop parse
drop right
drop left
drop :bad
caught invalid bad
drop parse
decoded ok
drop right
drop left
used :ok
drop :ok
done 2
""", b""))
    # Replace only main, keeping the entire production fetch/query path even on errors.
    src = (tree / "examples/loopback-json/main.yv").read_text()
    expect(src.count("\nfn main() {"), 1, "main entry")
    repeat = scratch / "repeat.yv"
    repeat.write_text(src.split("\nfn main() {")[0] + """
fn main() {
    for i in 0..128 {
        assert(query("missing") == 1)
        assert(query("name") == 0)
    }
}
""")
    case(build(repeat), (), b"", (0, b"Yavo\n" * 128, MISSING * 128),
         setup=lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (24, 24)))
    print("GCC ASan/UBSan + YV_ALLOC_CHECK: try/borrow/Drop success and failure;"
          " 256 loopback exchanges (128 misses + 128 hits, one process, fd limit 24). LSan off.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("compiler", "baseline", "checkout", "csv", "loop"):
        parser.add_argument("--" + key, type=lambda p: Path(p).resolve(strict=True), required=True)
    args = parser.parse_args()
    print("compiler:", digest(args.compiler))
    for i, app in enumerate(APPS):
        old = args.baseline / "examples" / app
        new = args.checkout / "examples" / app
        binary = (args.csv, args.loop)[i]
        expect(digest(old / "main.yv"), SOURCE[i], app)
        expect(digest(old / "check.py"), CHECK[i], app)
        print(app, "source:", digest(new / "main.yv"), "binary:", digest(binary), flush=True)
        sp.run([sys.executable, "-B", old / "check.py", binary], check=True, timeout=150)
    supplemental(args.csv, args.loop)
    lifetime(args.compiler, args.baseline)
    with tempfile.TemporaryDirectory(prefix="d8-probe-") as temp:
        sanitized(args.compiler, args.checkout, Path(temp))


if __name__ == "__main__":
    main()

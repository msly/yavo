#!/usr/bin/env python3
"""Offline native-build black-box gates. No network, compiler override, or source rewrite."""
import argparse
import base64
import hashlib
import json
import os
import resource
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zlib

HERE = Path(__file__).resolve().parent
BINDINGS = ["reverse", "xor", "long", "unset", "partial", "zero"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--zig", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True, help="new, dedicated directory")
    parser.add_argument("--zlib-archive", type=Path, help="explicit existing local libz.a")
    parser.add_argument("--zlib-include", type=Path, help="directory containing zlib.h")
    parser.add_argument("--base", type=Path, help="optional original compiler")
    args = parser.parse_args()
    compiler, zig, work = args.compiler.resolve(), args.zig.resolve(), args.work.resolve()
    work.mkdir()
    (work / "tmp").mkdir()
    (work / "out").mkdir()
    (work / "obj space").mkdir()
    for name in ("reverse.c", "xor.c", "codec.yv", "main.yv", "zlib_shim.c", "zlib.yv"):
        shutil.copyfile(HERE / name, work / name)
    env = dict(os.environ, YAVO_HOME=str(zig.parent.parent.parent),
               TMPDIR=str(work / "tmp"), TEMP=str(work / "tmp"), TMP=str(work / "tmp"),
               YAVO_CACHE_DIR=str(work / "memo"), YAVO_CACHE_TRACE="1")
    env.pop("YAVO_CC", None)
    env.pop("YAVO_NO_CACHE", None)
    env["YAVO_ALLOC_CHECK"] = "1"
    env.setdefault("ZIG_LOCAL_CACHE_DIR", str(work / "zig-local"))
    env.setdefault("ZIG_GLOBAL_CACHE_DIR", str(work / "zig-global"))
    rows = []
    cases = []
    report = {"compiler": sha(compiler.read_bytes()), "zig": sha(zig.read_bytes()),
              "rows": rows, "cases": cases, "passed": False, "zlib": None}

    def checkpoint():
        (work / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")

    def run(label, argv, code=0, stdout=None, diagnostic=None, fd_limit=None):
        cmd = [str(x) for x in argv]
        start = time.monotonic()
        try:
            def lower_fd():
                resource.setrlimit(resource.RLIMIT_NOFILE, (fd_limit, fd_limit))
            p = subprocess.run(cmd, cwd=work, env=env, capture_output=True, timeout=120,
                               preexec_fn=lower_fd if fd_limit is not None else None)
            result, out, err, timed_out = p.returncode, p.stdout, p.stderr, False
        except subprocess.TimeoutExpired as e:
            result, out, err, timed_out = 124, e.stdout or b"", e.stderr or b"", True
        ok = (not timed_out and result == code and
              (stdout is None or (stdout == out and not err)) and
              (diagnostic is None or diagnostic.encode() in err))
        rows.append({"label": label, "command": cmd, "exit": result,
                     "expected": code, "time": time.monotonic() - start,
                     "stdout": base64.b64encode(out).decode(), "stderr": base64.b64encode(err).decode(),
                     "timed_out": timed_out, "fd_limit": fd_limit, "passed": ok})
        checkpoint()
        if not ok:
            raise AssertionError(f"{label}: exit {result}, expected {code}; {err[:1000]!r} {out[:120]!r}")
        return out

    def case(label, condition):
        cases.append({"label": label, "passed": bool(condition)})
        checkpoint()
        if not condition:
            raise AssertionError(label)

    def write(name, data):
        path = work / name
        path.write_text(data)
        return name

    def native(label, source, output, symbols, objects, **kwargs):
        argv = [compiler, "native-build", source, "-o", output]
        for symbol in symbols:
            argv += ["--bind", symbol]
        for obj in objects:
            argv += ["--object", obj]
        result = run(label, argv, **kwargs)
        # The driver owns and removes only its own native temporary directory.
        case(label + "-private-cleanup", not any((work / "tmp").glob("yavo-native-*")))
        return result

    rev, xor, archive = "obj space/reverse.o", "obj space/xor.o", "obj space/independent.a"
    run("reverse-object", [zig, "cc", "-c", "-O2", "reverse.c", "-o", rev])
    run("xor-object", [zig, "cc", "-c", "-O2", "xor.c", "-o", xor])
    run("xor-archive", [zig, "ar", "rcs", archive, xor])
    syms = ["yavo_native_" + n for n in BINDINGS]
    native("transform-build", "main.yv", "out/transform", syms, [rev, archive])
    run("transform-run", ["out/transform"], stdout=b"native transforms 128+bounds passed\n")
    run("transform-low-fd", ["out/transform"], stdout=b"native transforms 128+bounds passed\n", fd_limit=24)
    single = write("single.yv", '''use std/native
fn main() {
    let src: Vec[byte] = [3, 9]
    var out: Vec[byte] = []
    let n = native.transform("yavo_native_reverse", src, &out, 2) catch _ { panic("native") }
    assert(n == 2)
    println(out[0])
}
''')
    sym = [syms[0]]
    if args.base:
        run("base-no-native", [args.base.resolve(), "check", single], code=1, diagnostic="U0001")
    for command in ("check", "build", "run", "emit-c"):
        suffix = [] if command in ("check", "run") else ["-o", "out/ordinary-reject"]
        run("default-" + command, [compiler, command, single, *suffix], code=1, diagnostic="U0001")
        case(command + "-no-output", not (work / "out/ordinary-reject").exists())
    # In the ordinary checker, a user module of the same name remains ordinary.
    write("native.yv", "pub fn value() -> int { return 7 }\n")
    shadow = write("user-module.yv", "use native\nfn main() { println(native.value()) }\n")
    run("user-module", [compiler, "run", shadow, "--release"], stdout=b"7\n")

    negative = {
        "unbound": ('native.transform("yavo_native_other", src, &out, 2)', "U0001"),
        "dynamic": ('native.transform(name, src, &out, 2)', "E0001"),
        "same-owner": ('native.transform("yavo_native_reverse", out, &out, 2)', "E0102"),
        "slice-overlap": ('native.transform("yavo_native_reverse", out[0..1], &out, 2)', "E0102"),
        "wrong-type": ('native.transform("yavo_native_reverse", "text", &out, 2)', "E0001"),
        "missing-inout": ('native.transform("yavo_native_reverse", src, out, 2)', "E0001"),
        "move-later": ('native.transform("yavo_native_reverse", src, &out, consume(out))', "E0102"),
    }
    for label, (call, diagnostic) in negative.items():
        source = write(label + ".yv", '''use std/native
fn consume(item: sink Vec[byte]) -> int { return item.len() }
fn main() {
    let name = "yavo_native_reverse"
    let src: Vec[byte] = [1]
    var out: Vec[byte] = [2]
    let _n = ''' + call + ''' catch _ { panic("unexpected") }
}
''')
        native(label, source, "out/" + label, sym, [rev], code=1, diagnostic=diagnostic)
        case(label + "-no-output", not (work / "out" / label).exists())
    live = write("live.yv", '''use std/native
fn main() {
    let src: Vec[byte] = [1]
    var out: Vec[byte] = [2]
    let view = out[0..1]
    let _n = native.transform("yavo_native_reverse", src, &out, 2) catch _ { panic("unexpected") }
    println(view[0])
}
''')
    native("live-view", live, "out/live", sym, [rev], code=1, diagnostic="E0102")
    readonly = write("readonly.yv", '''use std/native
fn bad(src: []byte, out: Vec[byte]) {
    let _n = native.transform("yavo_native_reverse", src, &out, 2) catch _ { panic("unexpected") }
}
fn main() {}
''')
    native("readonly", readonly, "out/readonly", sym, [rev], code=1, diagnostic="E0014")

    # The shared fixed-dir binary reader preserves the old text validation
    # and regular-file boundary. Repeated borrow/read/drop under one root.
    (work / "raw").write_bytes(bytes([0,255,1]))
    (work / "raw-link").symlink_to("raw")
    read_dir = write("dir-read.yv", """use std/fs
fn expect(e: fs.ReadError, wanted: int) -> int {
    match e {
        .Utf8(offset) => assert(wanted == 1 && offset == 1)
        .Io(_) => assert(wanted == 2)
        .InvalidPath => assert(wanted == 3)
        .TooLarge => assert(wanted == 4)
        .InvalidLimit => assert(wanted == 5)
    }
    return -1
}
fn reject(root: fs.Dir, path: str, bound: int, wanted: int) {
    let _x = fs.readDirBytes(root, path, bound) catch e {
        let _ = expect(e, wanted)
        return
    }
    panic("unexpected binary read")
}
fn textReject(root: fs.Dir) {
    let _x = fs.readDirText(root, "raw", 3) catch e {
        let _ = expect(e, 1)
        return
    }
    panic("unexpected UTF8")
}
fn main() {
    let root = fs.openDir(".") catch _ { panic("root") }
    for i in 0..128 {
        let raw = fs.readDirBytes(root, "raw", 3) catch _ { panic("raw") }
        assert(raw.len() == 3 && raw[0] == 0 && raw[1] == 255 && raw[2] == 1)
        reject(root, "raw", 2, 4)
    }
    reject(root, "raw", 16777217, 5)
    reject(root, "raw-link", 3, 2)
    textReject(root)
    println("directory binary read passed")
}
""")
    run("directory-binary-build", [compiler, "build", read_dir, "--release", "-o", "out/directory-reader"])
    run("directory-binary-read", ["out/directory-reader"], stdout=b"directory binary read passed\n")
    run("directory-binary-read-low-fd", ["out/directory-reader"], stdout=b"directory binary read passed\n", fd_limit=24)

    # New-file publication must not replace existing paths even when the
    # backend succeeds, or when a link fails. Test actual content/identity.
    sentinel = work / "out/existing"
    sentinel.write_bytes(b"sentinel")
    rev_before = (work / rev).read_bytes()
    src_before = (work / single).read_bytes()
    native("existing-output", single, "out/existing", sym, [rev], code=3, diagnostic="cannot publish")
    native("source-as-output", single, single, sym, [rev], code=3, diagnostic="cannot publish")
    native("object-as-output", single, rev, sym, [rev], code=3, diagnostic="cannot publish")
    (work / "out/link").symlink_to("not-present")
    native("dangling-output", single, "out/link", sym, [rev], code=3, diagnostic="cannot publish")
    case("existing-output-preserved", sentinel.read_bytes() == b"sentinel" and
         (work / rev).read_bytes() == rev_before and (work / single).read_bytes() == src_before and
         (work / "out/link").is_symlink() and not (work / "out/not-present").exists())

    for label, obj in (("missing-object", "missing.o"), ("response-file", "@response.o"),
                       ("absolute", "/tmp/missing.o"), ("parent", "../thing.o")):
        rc = 3 if label == "missing-object" else 2
        native(label, single, "out/" + label, sym, [obj], code=rc)
    for label, symbol in (("raw-symbol", "system"), ("injection", "yavo_native_x;main")):
        native(label, single, "out/"+label, [symbol], [rev], code=2)
    native("duplicate-bind", single, "out/duplicate-bind", [sym[0],sym[0]], [rev], code=2)
    native("duplicate-object", single, "out/duplicate-object", sym, [rev,rev], code=2)
    run("arbitrary-flag", [compiler, "native-build", single, "-o", "out/flags",
                            "--bind", sym[0], "--object", rev, "--target", "x86_64-linux-musl"], code=2)
    (work / "bad.o").write_bytes(b"INPUT (bad)")
    (work / "thin.a").write_bytes(b"!<thin>\n")
    (work / "link.o").symlink_to(rev)
    os.mkfifo(work / "fifo.o")
    for label, obj in (("script-object","bad.o"), ("thin-archive","thin.a"),
                       ("symlink-object","link.o"), ("fifo-object","fifo.o")):
        native(label, single, "out/"+label, sym, [obj], code=3)
    # Explicitly reject aliased regular input under the same cwd root.
    os.link(work / rev, work / "hard.o")
    native("hardlink-object", single, "out/hardlink", sym, ["hard.o"], code=3)
    (work / "hard.o").unlink()
    foreign = "aarch64-linux-gnu" if os.uname().machine == "x86_64" else "x86_64-linux-gnu"
    run("wrong-target-object", [zig, "cc", "-target", foreign, "-c", "reverse.c", "-o", "foreign.o"])
    native("wrong-target", single, "out/wrong-target", sym, ["foreign.o"], code=3)
    shutil.copyfile(work / rev, work / "duplicate.o")
    native("duplicate-symbol", single, "out/existing", sym, [rev,"duplicate.o"], code=4)
    native("unresolved-symbol", single, "out/unresolved", sym, [xor], code=4)
    case("link-failure-preserves-existing", sentinel.read_bytes() == b"sentinel" and not (work / "out/unresolved").exists())

    # Same declared symbol and path, changed object bytes. No old result or
    # output memo can satisfy the second explicit native build.
    native("original-object", single, "out/original", sym, [rev])
    run("original-object-run", ["out/original"], stdout=b"9\n")
    write("changed.c", """#include <stdint.h>
int32_t yavo_native_reverse(const uint8_t *s, uint64_t n, uint8_t *d,
uint64_t c, uint64_t *w) { if(c<n)return -1; for(uint64_t i=0;i<n;++i)d[i]=s[i]; *w=n;return 0; }
""")
    run("changed-object", [zig, "cc", "-c", "-O2", "changed.c", "-o", rev])
    case("changed-object-hash", sha((work / rev).read_bytes()) != sha(rev_before))
    native("changed-build", single, "out/changed", sym, [rev])
    run("changed-run", ["out/changed"], stdout=b"3\n")
    case("explicit-native-no-output-memo", not (work / "memo").exists() or
         not any((work / "memo").glob("selfhost-output-*.memo")))
    plain = write("plain.yv", 'fn main() { println("ordinary") }\n')
    run("ordinary-build", [compiler, "build", plain, "--release", "-o", "out/existing"])
    run("ordinary-run", ["out/existing"], stdout=b"ordinary\n")

    if (args.zlib_archive is None) != (args.zlib_include is None):
        raise ValueError("provide both --zlib-archive and --zlib-include")
    if args.zlib_archive is not None:
        zarchive = "obj space/libz.a"
        shutil.copyfile(args.zlib_archive, work / zarchive)
        report["zlib"] = {"archive_sha256": sha((work / zarchive).read_bytes()),
                          "header_sha256": sha((args.zlib_include / "zlib.h").read_bytes()),
                          "reference_version": zlib.ZLIB_RUNTIME_VERSION}
        run("zlib-shim", [zig, "cc", "-c", "-O2", "-I", args.zlib_include.resolve(),
                          "zlib_shim.c", "-o", "obj space/zlib-shim.o"])
        native("zlib-build", "zlib.yv", "out/zlib",
               ["yavo_native_compress", "yavo_native_uncompress"], ["obj space/zlib-shim.o", zarchive])
        for label, data in (("empty",b""), ("csv",'a,b\n雪,é\n"a,b","c""d"\n'.encode()),
                            ("binary",bytes(range(256))*256)):
            path = work / "out" / label
            path.write_bytes(data)
            run("roundtrip-" + label, ["out/zlib", path], stdout=data)
            run("roundtrip-low-fd-" + label, ["out/zlib", path], stdout=data, fd_limit=24)
            compressed = run("encode-" + label, ["out/zlib", path, "encode"])
            case("reference-decode-" + label, zlib.decompress(compressed) == data)
            encoded = path.with_suffix(".z")
            encoded.write_bytes(zlib.compress(data, level=1))
            run("reference-encode-" + label, ["out/zlib", encoded, "decode"], stdout=data)
    else:
        report["zlib"] = {"skipped": "no explicit local development archive supplied"}

    report["passed"] = True
    checkpoint()
    print(f"{len(rows)} commands, {len(cases)} independent guards passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

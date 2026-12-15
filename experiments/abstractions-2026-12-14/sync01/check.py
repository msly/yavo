"""Portable std/sync.recvBatch gate with blocking and ownership controls."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXPECTED = (b"bounds ok\nowned and optional ok\n"
            b"words 4099 129\nproducers 4096 2048 4096\n")


def run(*args, work, rc=0, timeout=300):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    result = subprocess.run(args, cwd=work, input=b"", capture_output=True, timeout=timeout, env=env)
    if result.returncode != rc or result.stderr:
        raise AssertionError((args, result.returncode, result.stderr[:2000], result.stdout[:1000]))
    return result.stdout.replace(b"\r\n", b"\n") if os.name == "nt" else result.stdout


def exercise(binary, work):
    # Bound runtime: an implementation that reads past the limit can deadlock
    # on a deliberately open channel with no pending senders.
    actual = run(binary, work=work, timeout=45)
    if actual != EXPECTED:
        raise AssertionError((binary.name, actual[:500], EXPECTED))
    print(binary.name, "boundaries, ownership, 4099 strings and 4096 two-producer values passed",
          flush=True)


def diagnostics(yavo, work):
    def reject(name, source, code, line):
        entry = work / (name + ".yv")
        entry.write_bytes((source + "\n").encode())
        report = json.loads(run(yavo, "check", entry, "--json", work=work, rc=1))
        actual = [(Path(d["file"]).name, d["code"], d["line"])
                  for d in report["diagnostics"] if d["severity"] == "ERROR"]
        if actual != [(entry.name, code, line)]:
            raise AssertionError((name, code, line, report))
        print(name, code, line)
        return entry

    reject("collision", "use std/sync\nuse sync\nfn main() {}", "E0011", 2)
    reject("reverse", "use sync\nuse std/sync\nfn main() {}", "E0011", 1)
    header = "use std/sync\nfn main() {\n    let ch = Channel[int]{cap: 1}\n    "
    for name, statement, code, line in (
        ("wrongLimit", "let _r = sync.recvBatch[int](ch, true)", "E0001", 4),
        ("wrongPayload", "let _r = sync.recvBatch[String](ch, 1)", "E0001", 4),
        ("notChannel", "let _r = sync.recvBatch[int](Mutex(1), 2)", "E0001", 4),
        ("missingArg", "let _r = sync.recvBatch[int](ch)", "E0012", 4),
        ("extraArg", "let _r = sync.recvBatch[int](ch, 1, 2)", "E0012", 4),
        ("extraType", "let _r = sync.recvBatch[int,String](ch, 1)", "E0001", 4),
        ("wrongResult", "let _r: Vec[String] = sync.recvBatch[int](ch, 1)", "E0001", 4),
        ("moved", "let _other = ch\n    let _r = sync.recvBatch[int](ch, 1)", "E0402", 5),
        ("borrowed", "let c = Channel[str]{cap: 1}\n    let _r = sync.recvBatch[str](c, 1)", "E0704", 4),
        ("nonSend", "let c = Channel[Rc[int]]{cap: 1}\n    let _r = sync.recvBatch[Rc[int]](c, 1)", "E0701", 4),
    ):
        reject(name, header + statement + "\n}", code, line)
    source = "fn main() {\n    let ch = Channel[int]{cap: 1}\n    let _r = sync.recvBatch[int](ch, 0)\n}"
    entry = reject("missingImport", source, "E0010", 2)
    before = entry.read_bytes()
    run(yavo, "fix", entry, "--json", work=work)
    if entry.read_bytes() != b"use std/sync\n" + before:
        raise AssertionError("missing import not repaired exactly")
    run(yavo, "check", entry, work=work)
    print("missing import repair passed")


def check(yavo, gcc, work):
    (work / "std").mkdir()
    (work / "std/sync.yv").write_bytes(b"must not be parsed\n")
    (work / "sync.yv").write_bytes(b"pub fn recvBatch(s: str) -> int { return s.len() }\n")
    for stem, source in (
        ("local", 'use sync\nfn main() { println(sync.recvBatch("local")) }'),
        ("legacy", "use std/sync\nfn main() { let ch = Channel[int]{cap: 1}\n    ch.close() }"),
    ):
        control = work / (stem + ".yv")
        control.write_bytes((source + "\n").encode())
        run(yavo, "check", control, work=work)
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    diagnostics(yavo, work)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("sync-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags, work=work)
        exercise(binary, work)
    if gcc:
        c, binary = work / "probe.c", work / "sync-asan-ubsan"
        run(yavo, "emit-c", entry, "-o", c, work=work)
        run(gcc, "-pthread", "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie",
            "-no-pie", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
            "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime", c, "-o", binary, work=work)
        symbols = run("nm", "-u", binary, work=work)
        for marker in (b"__asan_report_", b"__ubsan_handle_"):
            if marker not in symbols:
                raise AssertionError(("missing instrumentation", marker))
        print("generated C: ASan and UBSan instrumentation verified")
        exercise(binary, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux: run generated C with GCC ASan/UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-sync-") as temp:
        check(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

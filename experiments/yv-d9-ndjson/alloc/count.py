"""Count direct allocator requests for the frozen D9 CLI; never used for timing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
APP = "examples/ndjson-to-csv/main.yv"
FLAGS = ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s"]


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def build(root, compiler, zig, temp):
    src = temp / "app.c"
    run = temp / "counted"
    subprocess.run([compiler, "emit-c", APP, "-o", src], cwd=root, check=True)
    rt = root / "compiler/runtime/yavo_rt.h"
    private = rt.read_text()
    # Instrument only the temporary include. Every heap request is counted
    # once; yv_grow_capped additionally attributes its calls to source sites.
    for old, new in (
        ("static char yv_out_buf", '#include "counter.h"\nstatic char yv_out_buf'),
        ("void *p = realloc(*ptr, bytes);",
         "void *p = realloc(*ptr, bytes);\n    d9_site_add(line, col, fresh, bytes);"),
        ("void *p = realloc(yv_args.ptr,",
         "if (!yv_args.ptr) ++d9_argv;\n        void *p = realloc(yv_args.ptr,"),
        ("static int yv_rt_exit(void) {", "static int yv_rt_exit(void) {\n    d9_report();"),
        ("    _exit(code);", "    d9_report();\n    _exit(code);"),
    ):
        if private.count(old) != 1:
            raise ValueError(f"runtime drift at {old}")
        private = private.replace(old, new)
    (temp / "yavo_rt.h").write_text(private)
    subprocess.run([zig, "cc", *FLAGS, "-I", HERE, src, "-o", run], check=True)
    return run, {"app": sha(root / APP), "compiler": sha(compiler), "c": sha(src),
                 "runtime": sha(rt), "zig": sha(zig), "flags": FLAGS,
                 "counter": sha(HERE / "counter.h"), "script": sha(Path(__file__))}


def count(run, args, stdin, expected):
    with tempfile.TemporaryFile() as receipt:
        fd = receipt.fileno()
        source = {"input": stdin} if isinstance(stdin, bytes) else {"stdin": stdin}
        p = subprocess.run([run, *args], **source, capture_output=True, timeout=90,
                           env={**os.environ, "D9_COUNTS_FD": str(fd)}, pass_fds=(fd,))
        actual = {"exit": p.returncode, "stderr": p.stderr.decode(),
                  "stdout": hashlib.sha256(p.stdout).hexdigest(), "stdout_bytes": len(p.stdout)}
        if any(expected[k] != v for k, v in actual.items()):
            raise AssertionError((actual, expected))
        receipt.seek(0)
        m, c, first, resize, frees, requested, argv = map(int, receipt.readline().split())
        sites = {}
        for row in receipt:
            site, a, r, b = row.decode().split()
            sites[site] = [int(a), int(r), int(b)]
    fresh = m + c + first
    classified = [sum(x) for x in zip(*sites.values())]
    if not sites or argv != 1 or fresh != frees + argv or any(
            v > limit for v, limit in zip(classified, (fresh, resize, requested))):
        raise AssertionError((fresh, resize, frees, requested, sites))
    return {**actual, "calls": fresh + resize, "fresh": fresh, "resize": resize,
            "free_nonnull": frees, "argv_process_lifetime": argv, "requested": requested, "malloc": m, "calloc": c,
            "realloc_null": first, "grow_sites": sites}


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "yavo", "zig", "inputs"):
        arg.add_argument("--" + name, type=Path, required=True)
    arg.add_argument("--golden", type=Path, default=HERE.parent / "bench/golden.json")
    arg.add_argument("cases", nargs="*", help="default: all frozen scales")
    opts = arg.parse_args()
    truth = json.loads(opts.golden.read_text())["scales"]
    with tempfile.TemporaryDirectory(prefix="yv-d9-count-") as tmp:
        run, meta = build(opts.root.resolve(), opts.yavo.resolve(), opts.zig.resolve(), Path(tmp))
        result = {"build": meta, "golden": sha(opts.golden), "controls": {}, "scales": {}}
        # Unselected invalid member, fail vs skip, and escaped duplicate key.
        data = b'{"x":7}\r\n{"x":3,"a":[1,]}\n{"x":1,"\\u0078":2}'
        for skip, code, out, err in ((False, 3, b"x\n7\n", "error: line 2 byte 14\n"),
                                      (True, 0, b"x\n7\n2\n", "skipped=1\n")):
            args = (["--skip-invalid"] if skip else []) + ["--fields", "x", "-"]
            expected = {"exit": code, "stderr": err, "stdout": hashlib.sha256(out).hexdigest(),
                        "stdout_bytes": len(out)}
            result["controls"]["skip" if skip else "fail"] = count(run, args, data, expected)
        for case in opts.cases or truth:
            row = truth[case]
            path = opts.inputs / case
            if path.stat().st_size != row["bytes"] or sha(path) != row["stdin"]:
                raise AssertionError(f"input drift: {case}")
            with path.open("rb") as f:
                result["scales"][case] = count(run, row["args"], f, row)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

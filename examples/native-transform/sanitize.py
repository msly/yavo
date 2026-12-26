#!/usr/bin/env python3
"""Independent Linux ASan/UBSan of real generated C; fixed-width cross ABI probes."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "selfhost"))
from bootstrap import COMPILER_PARTS, COMPILER_ENTRY


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "zig", "work", "cc", "zlib-archive", "zlib-include"):
        ap.add_argument("--" + name, type=Path, required=True)
    a = ap.parse_args()
    work = a.work.resolve()
    work.mkdir()
    (work / "tmp").mkdir()
    modules = work / "generator"
    modules.mkdir()
    for part in COMPILER_PARTS:
        if part != COMPILER_ENTRY:
            shutil.copyfile(ROOT / "selfhost" / part, modules / part)
    shutil.copyfile(HERE / "emit_driver.yv", modules / "emit_driver.yv")
    # Stable fixture path and exact checked emitted bytes.
    shutil.copyfile(HERE / "sanitizer.yv", work / "sanitizer.yv")
    env = dict(os.environ, YAVO_HOME=str(a.zig.resolve().parent.parent.parent),
               TMPDIR=str(work / "tmp"), TEMP=str(work / "tmp"), TMP=str(work / "tmp"),
               YAVO_ALLOC_CHECK="1")
    env.pop("YAVO_CC", None)
    env.setdefault("ZIG_LOCAL_CACHE_DIR", str(work / "zig-local"))
    env.setdefault("ZIG_GLOBAL_CACHE_DIR", str(work / "zig-global"))
    rows = []
    report = {"rows": rows, "passed": False, "generated": None, "lsan": None}

    def save():
        (work / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")

    def run(label, argv, extra=None, allowed=(0,), stdout=None, cwd=work, timeout=300):
        command = [str(x) for x in argv]
        start = time.monotonic()
        result = subprocess.run(command, cwd=cwd, env=dict(env, **(extra or {})),
                                capture_output=True, timeout=timeout)
        ok = result.returncode in allowed and (stdout is None or result.stdout == stdout)
        row = {"label": label, "argv": command, "exit": result.returncode,
               "stdout_bytes": len(result.stdout), "stdout_sha256": hashlib.sha256(result.stdout).hexdigest(),
               "stderr": base64.b64encode(result.stderr).decode(), "time": time.monotonic() - start, "passed": ok}
        # C output is stored unchanged below; no duplicate huge base64 in receipt.
        if label != "generate":
            row["stdout"] = base64.b64encode(result.stdout).decode()
        rows.append(row)
        save()
        if not ok:
            raise AssertionError(f"{label}: {result.returncode} {result.stderr[:1000]!r}")
        return result

    compiler, zig = a.compiler.resolve(), a.zig.resolve()
    emitter = work / "emitter"
    run("build-generator-client", [compiler, "build", "emit_driver.yv", "--release", "-o", emitter], cwd=modules)
    generated = run("generate", [emitter, "sanitizer.yv"]).stdout
    (work / "program.c").write_bytes(generated)
    report["generated"] = hashlib.sha256(generated).hexdigest()
    save()
    rt = ROOT / "compiler/runtime"
    flags = ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O1", "-g",
             "-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
             "-I", rt, "-pthread"]
    common = [HERE / "reverse.c", HERE / "xor.c"]
    san = work / "san"
    run("independent-sanitizer-build", [a.cc.resolve(), *flags, "-I", a.zlib_include.resolve(),
                                       work / "program.c", *common, HERE / "zlib_shim.c",
                                       a.zlib_archive.resolve(), "-lm", "-o", san])
    abi = work / "abi-san"
    run("abi-sanitizer-build", [a.cc.resolve(), *flags, HERE / "audit_abi.c", *common, "-lm", "-o", abi])
    for label, executable, expected in (("generated", san, b"sanitized generated transform passed\n"),
                                        ("abi", abi, b"native ABI guard passed\n")):
        # Try LSan honestly and treat only an identified ptrace-environment
        # restriction as unavailable. Any actual leak or sanitizer error fails.
        settings = {"ASAN_OPTIONS": "detect_leaks=1:halt_on_error=1:abort_on_error=1",
                    "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1"}
        attempt = run(label+"-lsan", [executable], settings, allowed=(0,1,-6,134))
        if attempt.returncode == 0:
            assert attempt.stdout == expected and not attempt.stderr
            report["lsan"] = "passed" if report["lsan"] is None else report["lsan"]
        else:
            rows[-1]["passed"] = False
            save()
            if b"LeakSanitizer does not work under ptrace" not in attempt.stderr:
                raise AssertionError("genuine sanitizer or leak failure")
            report["lsan"] = "unavailable: ptrace restriction (not pass)"
            settings["ASAN_OPTIONS"] = "detect_leaks=0:halt_on_error=1:abort_on_error=1"
            run(label+"-asan-ubsan", [executable], settings, stdout=expected)
        save()
    # Compile/link ABI guard including the real runtime typedef; targets are
    # foreign objects and binaries, *not* native native-build support or runs.
    for target, suffix in (("x86_64-windows-gnu", ".exe"), ("aarch64-macos", ""),
                           ("aarch64-linux-musl", "")):
        run("abi-cross-link-"+target, [zig, "cc", "-target", target, "-O2", "-s", "-std=c17",
            "-fno-strict-aliasing", "-Werror=incompatible-pointer-types", "-I", rt,
            HERE / "audit_abi.c", *common, "-o", work / ("abi-"+target+suffix)])
    report["passed"] = True
    save()
    print("generated C and direct ABI audit: ASan/UBSan passed; three cross links, not native executions;", report["lsan"])


if __name__ == "__main__":
    main()

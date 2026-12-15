"""Test signed hex conversion through a synchronized owned channel."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXPECTED = b'-48271\n-182605794|-182606|206|2\n-1291394886|-1291395|114|6\n-1914720637|-1914721|363|3\n'


def check(yavo, cc, work):
    def run(*args):
        env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                   UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
        result = subprocess.run(args, cwd=work, input=b"", capture_output=True, timeout=300, env=env)
        if result.returncode or result.stderr:
            raise AssertionError((args, result.returncode, result.stderr[:2000], result.stdout[:1000]))
        return result.stdout.replace(b"\r\n", b"\n") if os.name == "nt" else result.stdout

    def verify(binary):
        actual = run(binary)
        if actual != EXPECTED:
            raise AssertionError((binary.name, actual[:500], EXPECTED))
        print(binary.name, "joint std consumer passed", flush=True)

    # Neither local files nor a fake project std/ directory may intercept imports.
    (work / "std").mkdir()
    for module in ("convert", "fmt", "math", "random", "sync", "time"):
        for folder in (work, work / "std"):
            (folder / (module + ".yv")).write_bytes(b"must not be parsed\n")
    entry = work / "probe.yv"
    shutil.copyfile(HERE / entry.name, entry)
    report = json.loads(run(yavo, "check", entry, "--json"))
    if report["diagnostics"] or [Path(x["path"]).name for x in report["sources"]] != [entry.name]:
        raise AssertionError(report)
    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / ("joint-" + mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", entry, "-o", binary, *flags)
        verify(binary)
    if cc:
        c, binary = work / "probe.c", work / "joint-asan-ubsan"
        run(yavo, "emit-c", entry, "-o", c)
        run(cc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-DYV_ALLOC_CHECK",
            "-I", ROOT / "compiler/runtime", c, "-pthread", "-lm", "-o", binary)
        symbols = run("nm", "-u", binary)
        for marker in (b"__asan_report_", b"__ubsan_handle_"):
            if marker not in symbols:
                raise AssertionError(("missing instrumentation", marker))
        verify(binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-joint-") as directory:
        check(args.compiler.resolve(), args.sanitize_cc, Path(directory).resolve())

"""Build both real tools, their explicit-index controls and a step-traced copy."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
APP = ROOT / "examples/adjacent"
SUFFIX = ".exe" if os.name == "nt" else ""
SAMPLE = b"2 2 5 5 5 1 9\n"
BOUNDS = b"-9223372036854775808 9223372036854775807"
# stdin, first inversion on stderr (or success), RLE stdout
VALID = (
    (b"", b"", b""),
    (b" \t\r\n\f\v", b"", b""),
    (b"-7", b"", b"-7 1\n"),
    (b"+007 7 07", b"", b"7 3\n"),
    (b"-3\r\n-2\v-2\f-0\t+0 0", b"", b"-3 1\n-2 2\n0 3\n"),
    (SAMPLE, b"pair 5: 5 > 1\n", b"2 2\n5 3\n1 1\n9 1\n"),
    (b"2 1 2 1", b"pair 1: 2 > 1\n", b"2 1\n1 1\n2 1\n1 1\n"),
    (BOUNDS, b"", b"-9223372036854775808 1\n9223372036854775807 1\n"),
    (b"9223372036854775807 -9223372036854775808",
     b"pair 1: 9223372036854775807 > -9223372036854775808\n",
     b"9223372036854775807 1\n-9223372036854775808 1\n"),
    (b"7\n" * 500_000, b"", b"7 500000\n"),
)
# A malformed suffix takes precedence over an earlier inversion.
INVALID = (
    (b"+", 2, b"invalid integer at field 1\n"),
    (b"0 9223372036854775808", 2, b"invalid integer at field 2\n"),
    (b"0 -9223372036854775809", 2, b"invalid integer at field 2\n"),
    (b"5 1 bad", 2, b"invalid integer at field 3\n"),
    (b"5 1 \xff", 3, b"could not read UTF-8 input\n"),
)


def run(*args, data=b"", expected=None):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    p = subprocess.run(args, input=data, capture_output=True, timeout=180, env=env)
    actual = p.returncode, p.stdout, p.stderr
    if expected is None:
        if p.returncode or p.stderr:
            raise AssertionError(p)
    elif actual != expected:
        raise AssertionError((args, data[:80], expected, actual))
    return p.stdout


def exercise(binary, name):
    for data, error, out in VALID:
        order = (1, b"", error) if error else (0, b"ok\n", b"")
        run(binary, data=data, expected=order if name == "order_check" else (0, out, b""))
    for data, code, error in INVALID:
        run(binary, data=data, expected=(code, b"", error))


def check(yavo, gcc, work):
    # Never add logging or a second traversal API to the installed source.
    indexed, traced = work / "explicit", work / "trace"
    for dest in (indexed, traced):
        dest.mkdir()
        shutil.copyfile(APP / "numbers.yv", dest / "numbers.yv")
    cursor = (APP / "adjacent.yv").read_text(encoding="utf-8")
    anchor = "    let start = pos.offset\n"
    if cursor.count(anchor) != 1:
        raise AssertionError("trace injection point changed")
    (traced / "adjacent.yv").write_text(
        cursor.replace(anchor, anchor + '    eprintln("step ${start}")\n'), encoding="utf-8")

    for name, fn in (("order_check", "checkOrder"), ("rle", "encode")):
        file = name + ".yv"
        shutil.copyfile(HERE / "explicit" / file, indexed / file)
        shutil.copyfile(APP / file, traced / file)
        for label, source in (("cursor", APP / file), ("index", indexed / file)):
            report = json.loads(run(yavo, "check", source, "--json"))
            if report["diagnostics"]:
                raise AssertionError(report)
            effects = {fn: "no_alloc", "numbers.read": "may_alloc", "execute": "may_alloc"}
            if label == "cursor":
                effects["adjacent.next"] = "no_alloc"
            for subject, effect in effects.items():
                r = json.loads(run(yavo, "allocations", subject, "--file", source, "--json"))
                if (r["status"], r["has_unknown"]) != (effect, False):
                    raise AssertionError((source, subject, r))
            for mode, flags in (("debug", ()), ("release", ("--release",))):
                binary = work / (name + "-" + label + "-" + mode + SUFFIX)
                run(yavo, "build", source, "-o", binary, *flags)
                exercise(binary, name)
            print(name, label, f"Debug + Release: {len(VALID) + len(INVALID)} cases per build", flush=True)

        if gcc:
            c = work / (name + ".c")
            binary = work / (name + "-asan")
            run(yavo, "emit-c", APP / file, "-o", c)
            run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
                "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime",
                c, "-o", binary)
            exercise(binary, name)
            print(name, "ASan/UBSan passed", flush=True)

        binary = work / (name + "-trace" + SUFFIX)
        run(yavo, "build", traced / file, "-o", binary)
        if name == "order_check":
            calls, rc, out, error = 5, 1, b"", b"pair 5: 5 > 1\n"
        else:
            # Six pairs, then one unsuccessful attempt at EOF.
            calls, rc, out, error = 7, 0, b"2 2\n5 3\n1 1\n9 1\n", b""
        trace = b"".join(f"step {i}\n".encode() for i in range(calls))
        run(binary, data=SAMPLE, expected=(rc, out, trace + error))
        run(binary, data=b"5 1 bad", expected=(2, b"", b"invalid integer at field 3\n"))
        print(name, calls, "next calls on sample; none on invalid input", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux only: use GCC for ASan/UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yavo-a4-") as folder:
        check(args.compiler.resolve(), args.sanitize_cc, Path(folder))

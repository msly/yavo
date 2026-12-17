"""Run the entry-point diagnostic and its suggested CLI repair end to end."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


TESTS = Path(__file__).resolve().parents[2] / "selfhost" / "tests"
ENTRY = "entry point must be fn main()"
HINT = (ENTRY + "; for exit codes, add `use std/os`, move the body to `fn run() -> int` "
        "and in main write `let status = run()` then `if status != 0 { os.exit(status) }`")


def run(*args, status=0):
    p = subprocess.run(args, capture_output=True, timeout=120)
    if p.returncode != status:
        raise AssertionError((args, p.returncode, p.stdout, p.stderr))
    return p.stdout, p.stderr


def check(yavo, work):
    src = work / "main.yv"
    for text, message in [
        ("fn main() -> int { return 2 }", HINT),
        ("fn main() -> i64 { return 1 }", HINT),
        ("fn main(n: int) -> int { return n }", ENTRY),
        ("fn main[T]() -> int { return 2 }", ENTRY),
        ("fn main() -> bool { return true }", ENTRY),
    ]:
        src.write_bytes((text + "\n").encode())
        _, err = run(yavo, "check", src, status=1)
        if not err.rstrip().endswith((":1:4: E0016: " + message).encode()):
            raise AssertionError((text, err))
        out, _ = run(yavo, "check", src, "--json", status=1)
        [d] = json.loads(out)["diagnostics"]
        if (d["code"], d["message"], d["primary"]["start"], d["primary"]["end"],
                d["fixes"]) != ("E0016", message, 3, 7, []):
            raise AssertionError((text, d))
    # An imported module may legitimately provide pub fn main() -> int.
    run(yavo, "check", TESTS / "modules" / "scopes" / "main.yv")
    print("E0016: 2 exit hints, 3 controls (text/JSON and exact span), imported main OK")

    src.write_bytes(b"""use std/os
fn run() -> int {
    return os.args().len() - 1
}
fn main() {
    let status = run()
    if status != 0 { os.exit(status) }
}
""")
    for mode, flags in [("debug", []), ("release", ["--release"])]:
        exe = work / (mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", src, "-o", exe, *flags)
        for code in (0, 1, 2):
            output = run(exe, *(["arg"] * code), status=code)
            if output != (b"", b""):
                raise AssertionError((mode, code, output))
        print(f"{mode}: repaired CLI exits 0/1/2")


def compare_rejects(yavo, baseline):
    cases = json.loads((TESTS / "cases.json").read_bytes())["cases"]
    count = 0
    for case in cases:
        if case["kind"] not in ("reject", "unsupported", "shared_unsupported"):
            continue
        cmd = ("check", TESTS / case["file"], "--json")
        if run(yavo, *cmd, status=1) != run(baseline, *cmd, status=1):
            raise AssertionError(case["file"])
        count += 1
    print(f"{count} existing reject/unsupported JSON outputs byte-identical")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yavo", type=Path)
    parser.add_argument("--baseline", type=Path, help="D2 compiler for byte comparison")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(args.yavo.resolve(), Path(tmp))
    if args.baseline:
        compare_rejects(args.yavo.resolve(), args.baseline.resolve())

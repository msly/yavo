"""Reproduce the process-batch err name collision through the public driver."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


PLAIN = "expected an identifier"
HINT = PLAIN + "; `err` is reserved for `err(...)`; choose another name"


def run(*args, status=0):
    p = subprocess.run(args, capture_output=True, timeout=120)
    if p.returncode != status:
        raise AssertionError((args, p.returncode, p.stdout, p.stderr))
    return p.stdout, p.stderr


def reject(yavo, src, marked, token="err", message=HINT):
    before, after = marked.split("@")
    if not after.startswith(token):
        raise AssertionError(marked)
    src.write_bytes((before + after).encode())
    line = before.count("\n") + 1
    col = len(before.rsplit("\n", 1)[-1]) + 1
    start = len(before.encode())
    _, err = run(yavo, "check", src, status=1)
    if not err.rstrip().endswith(f":{line}:{col}: E0020: {message}".encode()):
        raise AssertionError(err)
    out, _ = run(yavo, "check", src, "--json", status=1)
    [d] = json.loads(out)["diagnostics"]
    span = d["primary"]
    if (d["code"], d["message"], span["start"], span["end"], d["fixes"]) != (
            "E0020", message, start, start + len(token), []):
        raise AssertionError(d)


def check(yavo, work, capture):
    src = work / "main.yv"
    probe = Path(__file__).with_name("probe.yv").read_text(encoding="utf-8")
    for old, new in [
        ("    stderr:", "    @err:"),       # BatchOutcome declaration
        ("var stderr:", "var @err:"),       # worker buffer
        ("r.stderr", "r.@err"),             # CLI consumer
        ("{stderr}", "{@err: stderr}"),     # constructor
        ('readCode("") catch problem', 'readCode("") catch @err'),
    ]:
        reject(yavo, src, probe.replace(old, new, 1))
    reject(yavo, src, 'fn main() { let @fn = 1 }', "fn", PLAIN)
    reject(yavo, src, 'fn main() { let @"err" = 1 }', '"err"', PLAIN)
    print("E0020: 5 reserved err uses, 2 controls, text + JSON spans and no edits")
    if capture:
        run(yavo, "check", capture)
        text = capture.read_text(encoding="utf-8")
        reject(yavo, src, text.replace("var errors:", "var @err:", 1))
        print("runCapture: original probe OK, reserved buffer name rejected")

    # Empty program rejects before spawn; catch binds the error and err(...)
    # propagates it. Renaming a buffer must not change Result construction.
    src.write_bytes(probe.encode())
    for mode, flags in [("debug", []), ("release", ["--release"])]:
        exe = work / (mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", src, "-o", exe, *flags)
        out, err = run(exe)
        if out.replace(b"\r\n", b"\n") != b"1\ninvalid\n" or err:
            raise AssertionError((mode, out, err))
        print(f"{mode}: stderr buffer and process.Error propagation OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yavo", type=Path)
    parser.add_argument("--capture", type=Path, help="integrated yv-d4-capture/probe.yv")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-d4-diagnostic-") as tmp:
        check(args.yavo.resolve(), Path(tmp), args.capture)

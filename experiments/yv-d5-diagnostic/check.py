"""Check the deferred-cleanup hint and the explicit Result/cleanup sequence."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


PLAIN = "statement is outside the selfhost SH-1 subset (`defer`)"
HINT = PLAIN + ("; for cleanup, save a helper's result with `let result = work()` "
                "(no `try`), clean up explicitly, then handle or return `result`")


def run(*args, status=0):
    p = subprocess.run(args, capture_output=True, timeout=120)
    if p.returncode != status:
        raise AssertionError((args, p.returncode, p.stdout, p.stderr))
    return p.stdout, p.stderr


def reject(yavo, src, marked, message):
    before, after = marked.split("@")
    token = after.split()[0]
    src.write_bytes((before + after).encode())
    line = before.count("\n") + 1
    col = len(before.rsplit("\n", 1)[-1]) + 1
    start = len(before.encode())
    _, err = run(yavo, "check", src, status=1)
    if not err.rstrip().endswith(f":{line}:{col}: U0001: {message}".encode()):
        raise AssertionError(err)
    out, _ = run(yavo, "check", src, "--json", status=1)
    [d] = json.loads(out)["diagnostics"]
    span = d["primary"]
    if (d["code"], d["message"], span["start"], span["end"], d["fixes"]) != (
            "U0001", message, start, start + len(token), []):
        raise AssertionError(d)


def check(yavo, work, example):
    src = work / "main.yv"
    for stmt in ["defer http.close(listener)", "defer ch.close()", "defer handle.finish()"]:
        reject(yavo, src, f"fn main() {{\n    @{stmt}\n}}", HINT)
    for stmt in ["defer", "defer ch", "defer ch.", "defer ch.close", 'defer println("bye")',
                 'defer ch "." close()', 'defer ch.close "("']:
        reject(yavo, src, f"fn main() {{ @{stmt}", PLAIN)
    reject(yavo, src, "fn main() { @unsafe ch.close() }", PLAIN.replace("defer", "unsafe"))
    print("U0001: 3 cleanup hints, 8 controls (text + JSON spans, no automatic edit)")
    if example:
        run(yavo, "check", example)
        original = example.read_text(encoding="utf-8")
        marked = original.replace("try http.close(listener)", "@defer http.close(listener)", 1)
        reject(yavo, src, marked, HINT)
        print("loopback-json: explicit cleanup OK, deferred close rejected")

    probes = [("probe", b"success\nwork failed\nclose failed\nwork failed\n",
               "channel closed in all 4 outcomes, primary error wins")]
    if example:
        report = "260 successful + 260 timed-out helpers; 520 stale listener tokens Closed"
        probes.append(("listener", (report + "\n").encode(), report))
    for name, expected, report in probes:
        src = Path(__file__).with_name(name + ".yv")
        for mode, flags in [("debug", []), ("release", ["--release"])]:
            exe = work / (name + "-" + mode + (".exe" if os.name == "nt" else ""))
            run(yavo, "build", src, "-o", exe, *flags)
            out, err = run(exe)
            if out.replace(b"\r\n", b"\n") != expected or err:
                raise AssertionError((name, mode, out, err))
            print(f"{mode}: {report}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yavo", type=Path)
    parser.add_argument("--example", type=Path, help="check examples/loopback-json/main.yv and test loopback listener cleanup")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-d5-diagnostic-") as tmp:
        check(args.yavo.resolve(), Path(tmp), args.example)

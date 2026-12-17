"""Run from a fresh directory with a Yavo binary built from this checkout."""
import argparse
from pathlib import Path
import subprocess
import tempfile

PROGRAM = r'''use std/{io, os}

struct Buffer {
    line: String
}

fn main() {
    var buffer = Buffer{line: String{}}
    while true {
        let has = io.readLineInto(&buffer.line) catch _ { os.exit(8) }
        if !has { break }
        let n = buffer.line.len()
        println(format("${n}"))
    }
    if buffer.line.len() != 0 { os.exit(9) }
}
'''
REJECTS = {
    "immutable": ("let line = String{}", "io.readLineInto(&line)", "", "E0014"),
    "no-ampersand": ("var line = String{}", "io.readLineInto(line)", "", "E0001"),
    "wrong-type": ("var line = 1", "io.readLineInto(&line)", "", "E0001"),
    "live-borrow": ("var line = \" abc \".toString()\n    let view = line.trim()",
                    "io.readLineInto(&line)", "println(view)", "E0102"),
}
CASES = (
    ("empty", b"", 0, b""),
    ("empty-lines", b"\n\r\n", 0, b"0\n0\n"),
    ("crlf-and-final", b"x\r\nxyz", 0, b"1\n3\n"),
    ("terminal-cr-alone", b"x\r", 0, b"2\n"),
    ("long-line", b"a" * 262145 + b"\r\nb", 0, b"262145\n1\n"),
    ("many-lines", b"x\n" * 5000, 0, b"1\n" * 5000),
    ("utf8-valid-byte-length", "中🙂\n".encode(), 0, b"7\n"),
    ("utf8-invalid", b"a\xff\n", 8, b""),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yavo", type=Path, required=True)
    options = parser.parse_args()
    yavo = str(options.yavo.resolve())
    with tempfile.TemporaryDirectory(prefix="yv-d1-line-") as tmp:
        root = Path(tmp)
        source = root / "main.yv"
        source.write_text(PROGRAM, encoding="utf-8")
        for mode in ("debug", "release"):
            app = root / mode
            opts = ["--release"] if mode == "release" else []
            subprocess.run([yavo, "build", str(source), "-o", str(app), *opts], cwd=root,
                           check=True, timeout=120)
            for name, data, exit_code, stdout in CASES:
                p = subprocess.run([str(app)], cwd=root, input=data, capture_output=True, timeout=15)
                assert (p.returncode, p.stdout, p.stderr) == (exit_code, stdout, b""), (
                    mode, name, p.returncode, p.stdout[:200], p.stderr[:200]
                )
            print(f"readLineInto {mode}: {len(CASES)}/{len(CASES)}", flush=True)
        for name, (before, call, after, code) in REJECTS.items():
            source.write_text(
                f"use std/{{io, os}}\n\nfn main() {{\n    {before}\n"
                f"    let _ = {call} catch _ {{ os.exit(8) }}\n    {after}\n}}\n",
                encoding="utf-8",
            )
            p = subprocess.run([yavo, "check", str(source), "--json"], cwd=root,
                               capture_output=True, timeout=30)
            assert p.returncode != 0 and code.encode() in p.stdout + p.stderr, (
                name, code, p.returncode, p.stdout, p.stderr
            )
        print(f"readLineInto borrow/type rejects: {len(REJECTS)}/{len(REJECTS)}", flush=True)


if __name__ == "__main__":
    main()

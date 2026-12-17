"""Exercise field shorthand through the public compiler, not an AST mock."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


def run(*args, status=0):
    p = subprocess.run(args, capture_output=True, timeout=120)
    if p.returncode != status:
        raise AssertionError((args, p.returncode, p.stdout, p.stderr))
    return p.stdout


HEADER = """struct Item { line: int }
struct Row { text: String }
fn main() {
"""
# Mark the expected start of each diagnostic with @.
REJECT = [
    ("E0010", "let _ = Item{@line}"),
    ("E0010", "let other = 1\nlet _ = Item{@other}"),
    ("E0001", 'let line = "oops"\nlet _ = Item{@line}'),
    ("E0011", "let line = 1\nlet _ = Item{line, @line}"),
    ("E0011", "let line = 1\nlet _ = Item{line: 2, @line}"),
    ("E0011", "let line = 1\nlet _ = Item{line, @line: 2}"),
    ("E0018", "let line = 1\nlet _ = @Item{}"),
    ("E0402", 'let text = "x".toString()\nlet _ = Row{text}\nprintln(@text)'),
    ("E0102", 'var text = "x".toString()\nlet view = text[0..1]\nlet _ = Row{@text}\nprintln(view)'),
    ("E0020", "let line = 1\nlet _ = Item{line: @}"),
    ("E0020", "let line = 1\nlet _ = Item{line @+ 1}"),
    ("E0020", "let line = 1\nlet _ = Item{line @line}"),
    ("E0020", "let line = 1\nlet _ = Item{line @= 2}"),
    ("E0020", "let line = 1\nlet _ = Item{line@.value}"),
    ("E0020", "let line = 1\nlet _ = Item{line@()}"),
    ("E0020", "let line = [1]\nlet _ = Item{line@[0]}"),
    ("E0020", "let _ = Item{@return}"),
]


def check(yavo, work):
    src = work / "main.yv"
    for code, body in REJECT:
        marked = HEADER + body + "\n}\n"
        src.write_bytes(marked.replace("@", "").encode())
        d = json.loads(run(yavo, "check", src, "--json", status=1))["diagnostics"][0]
        if (d["code"], d["primary"]["start"]) != (code, marked.index("@")):
            raise AssertionError((code, body, d))
    print(f"{len(REJECT)} rejects with exact offsets")

    # Same source path, declaring tokens and line numbers. No later locals
    # whose generated C names depend on the number of tokens before them.
    template = """struct Pos { line: int, column: int }
fn main() { println(make(1, 2).column) }
fn make(line: int, column: int) -> Pos { return Pos{FIELDS} }
"""
    emitted = []
    for fields in ("line: line, column: column", "line, column"):
        src.write_bytes(template.replace("FIELDS", fields).encode())
        out = work / "out.c"
        run(yavo, "emit-c", src, "-o", out)
        emitted.append(out.read_bytes())
        out.unlink()
        alloc = json.loads(run(yavo, "allocations", "make", "--file", src, "--json"))
        if alloc["status"] != "no_alloc":
            raise AssertionError(alloc)
    if emitted[0] != emitted[1]:
        raise AssertionError("shorthand changed emitted C")
    print("explicit vs shorthand: identical C, both no_alloc")

    src.write_bytes(Path(__file__).with_name("probe.yv").read_bytes())
    fix = json.loads(run(yavo, "fix", src, "--dry-run", "--json"))
    if fix["would_change"] or fix["diagnostics"]:
        raise AssertionError(fix)
    for mode, flags in [("debug", []), ("release", ["--release"])]:
        exe = work / (mode + (".exe" if os.name == "nt" else ""))
        run(yavo, "build", src, "-o", exe, *flags)
        output = run(exe).replace(b"\r\n", b"\n")
        if output != b"2:5 offset false 3\n3\n2\n":
            raise AssertionError(output)
        print(mode + ": mixed, generic, moved and captured fields passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yavo", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(args.yavo.resolve(), Path(tmp))

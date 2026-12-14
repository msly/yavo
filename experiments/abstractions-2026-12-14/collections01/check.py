"""External consumer of an ordinary borrowed collections operation."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
run = runpy.run_path(str(HERE.parent / "iter01/check.py"))["run"]
EXPECTED = b"2 7 7 8 8\n7\n8\n10 20 90 80 20 30 80 70\neof 2 2\n"


def main(yavo, gcc, work):
    for module in ("adjacent", "iter", "collections"):
        shutil.copyfile(ROOT / "examples/adjacent" / (module + ".yv"), work / (module + ".yv"))
    entry = work / "duplicates.yv"
    shutil.copyfile(HERE / entry.name, entry)
    assert not json.loads(run(yavo, "check", entry, "--json", work=work))["diagnostics"]
    for subject in ("collections.firstAdjacentDuplicate", "iter.nextAdjacent", "adjacent.next"):
        effects = json.loads(run(yavo, "allocations", subject, "--file", entry, "--json", work=work))
        assert (effects["status"], effects["has_unknown"]) == ("no_alloc", False), (subject, effects)
        print(subject, "no_alloc", flush=True)
    for flags in ((), ("--release",)):
        run(yavo, "run", entry, *flags, work=work, output=EXPECTED)
    if gcc:
        c, binary = work / "duplicates.c", work / "duplicates-sanitized"
        run(yavo, "emit-c", entry, "-o", c, work=work)
        run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime",
            c, "-o", binary, work=work)
        run(binary, work=work, output=EXPECTED)
    for name, arg, action in (("direct_mutation", "owner", "owner.push(9)"),
                              ("slice_move", "owner[0..3]", "consume(owner)")):
        case = work / (name + ".yv")
        case.write_text(f"""use collections
fn consume(a: sink Vec[int]) {{ println(a.len()) }}
fn main() {{
    var owner = [1, 7, 7]
    let pair = collections.firstAdjacentDuplicate({arg}) ?? return
    {action}
    println(pair[1])
}}
""", encoding="utf-8")
        errors = json.loads(run(yavo, "check", case, "--json", work=work, rc=1))["diagnostics"]
        actual = [(Path(d["file"]).name,d["code"],d["line"]) for d in errors if d["severity"] == "ERROR"]
        assert actual == [(case.name, "E0102", 6)], actual
        print(name, "E0102", 6)
    print("collections01 passed: Debug + Release" + (" + ASan/UBSan" if gcc else ""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yavo-collections01-") as temp:
        main(args.compiler.resolve(), args.sanitize_cc, Path(temp).resolve())

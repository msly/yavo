"""A3: exercise the shipped .yv modules, their lifetimes and emitted code."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEMO = ROOT / "examples/adjacent"
EXPECTED = {
    "main": b"match=9 consumed=2\nresume=9,99 consumed=3\nrows=2,5;9 remaining=1\n",
    "shapes": b"0\n0\n2 5 5 9 2\n9 99 3\n6 3\n2 5 0 1\n99 0 5\n2\n9\n",
}


def run(*argv, rc=0, output=None):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    p = subprocess.run(argv, capture_output=True, timeout=300, env=env)
    if p.returncode != rc or p.stderr or (output is not None and p.stdout != output):
        raise AssertionError(p)
    return p.stdout


def rejections(yavo, work):
    def reject(name, text, code, anchor):
        path = work / (name + ".yv")
        path.write_text(text, encoding="utf-8")
        errors = [d for d in json.loads(run(yavo, "check", path, "--json", rc=1))["diagnostics"]
                  if d["severity"] == "ERROR"]
        line = next(i for i, s in enumerate(text.splitlines(), 1) if anchor in s)
        if not errors or (errors[0]["code"], errors[0]["line"]) != (code, line):
            raise AssertionError((name, line, errors))
        print(name, code, line, flush=True)

    for actual in ("owner", "owner[1..4]"):
        for action in ("owner.push(7)", "consume(owner)"):
            src = f"""use adjacent
fn consume(v: sink Vec[int]) {{ println(v.len()) }}
fn main() {{
    var owner = [0, 2, 5, 9]
    var pos = Cursor{{}}
    let pair = adjacent.next({actual}, &pos) ?? return
    {action}
    println(pair[1])
}}
"""
            name = ("direct" if actual == "owner" else "alias") + ("Move" if action.startswith("consume") else "Mutate")
            reject(name, src, "E0102", action)

    # Use the same accepted code, changing only the last use of the first view.
    shapes = (work / "shapes.yv").read_text(encoding="utf-8")
    before = "    println(a[0])\n    let b = embedded(&buf) ?? return"
    after = "    let b = embedded(&buf) ?? return\n    println(a[0])"
    if shapes.count(before) != 1:
        raise AssertionError("sequential loan control changed")
    reject("cursorStillBorrowed", shapes.replace(before, after), "E0102", "let b = embedded")
    source = (DEMO / "adjacent.yv").read_text(encoding="utf-8")
    wrong = source.replace("?[]int of items", "?[]int of pos") + "\nfn main() {}\n"
    reject("wrongOrigin", wrong, "E0303", "return items[")


def count_calls(gcc, work):
    # Select the actual demo functions by signature, not fixed numeric IDs.
    text = (work / "demo.c").read_text(encoding="utf-8")
    names = {}
    signatures = {
        "SEEK": r"yv_vec v_\d+, (sh_type_\d+) \*v_\d+, int64_t v_\d+",
        "WINDOW": r"yv_vec v_\d+, (sh_type_\d+) \*v_\d+",
        "ROW": r"yv_vec \*v_\d+",
    }
    for name, params in signatures.items():
        found = re.findall(r"^static (sh_optional_\d+) (sh_fn_\d+)\(" + params + r"\);$", text, re.M)
        if len(found) != 1:
            raise AssertionError((name, found))
        names[name + "_RESULT"], names[name], *cursor = found[0]
        if cursor and names.setdefault("CURSOR", cursor[0]) != cursor[0]:
            raise AssertionError("two cursor layouts")
    binary = work / "count"
    run(gcc, "-std=c17", "-O0", "-fno-builtin", "-DYV_ALLOC_CHECK",
        *("-D" + key + "=" + value for key, value in names.items()),
        "-I", work, "-I", ROOT / "compiler/runtime", HERE / "allocation_probe.c",
        "-Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc", "-o", binary)
    run(binary, output=b"")
    print("1,000,000 items: stop at 2, resume, exhaust at 999,999; zero wrapped allocations; positive control passed")


def check(yavo, gcc, work):
    for path in (DEMO / "adjacent.yv", DEMO / "rows.yv", DEMO / "main.yv", HERE / "shapes.yv"):
        shutil.copyfile(path, work / path.name)
    rejections(yavo, work)
    for name, expected in EXPECTED.items():
        entry = work / (name + ".yv")
        diagnostics = json.loads(run(yavo, "check", entry, "--json"))["diagnostics"]
        if diagnostics:
            raise AssertionError(diagnostics)
        for mode in ((), ("--release",)):
            run(yavo, "run", entry, *mode, output=expected)
        if gcc:
            c = work / ("demo.c" if name == "main" else "shapes.c")
            binary = work / (name + "-asan")
            run(yavo, "emit-c", entry, "-o", c)
            run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
                "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime",
                c, "-o", binary)
            run(binary, output=expected)
        print(name, "Debug/Release" + (" + ASan/UBSan" if gcc else ""), "passed", flush=True)
    for fn in ("firstAtLeast", "adjacent.next", "rows.next", "main"):
        r = json.loads(run(yavo, "allocations", fn, "--file", work / "main.yv", "--json"))
        expected = "may_alloc" if fn == "main" else "no_alloc"
        if (r["status"], r["has_unknown"]) != (expected, False):
            raise AssertionError((fn, r))
        print(fn, r["status"])
    if gcc:
        count_calls(gcc, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux only: use GCC for ASan/UBSan and linker wrapping")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yavo-a3-") as folder:
        check(args.compiler.resolve(), args.sanitize_cc, Path(folder))

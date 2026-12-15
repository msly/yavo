"""Real std imports from unrelated projects, with no adjacent, iter or collections source copied."""
from pathlib import Path
import argparse
import json
import runpy
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
run = runpy.run_path(str(HERE.parent / "iter01/check.py"))["run"]


def positive(yavo, work, gcc, name, expected, effects, files):
    entry = work / name
    report = json.loads(run(yavo, "check", entry, "--json", work=work))
    if report["diagnostics"] or sorted(Path(x["path"]).name for x in report["sources"]) != sorted(files):
        raise AssertionError(report)
    for subject, status in effects:
        row = json.loads(run(yavo, "allocations", subject, "--file", entry, "--json", work=work))
        if row["status"] != status or row["has_unknown"] != (status == "unknown"):
            raise AssertionError(row)
    for flags in ((), ("--release",)):
        run(yavo, "run", entry, *flags, work=work, output=expected)
    if gcc:
        source, exe = work / (name + ".c"), work / (name + ".san")
        run(yavo, "emit-c", entry, "-o", source, work=work)
        run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime",
            source, "-o", exe, work=work)
        run(exe, work=work, output=expected)
    print(name, "Debug + Release" + (" + ASan/UBSan" if gcc else ""), flush=True)


def check(yavo, work, gcc):
    subprocess.run([sys.executable, "-B", str(ROOT / "tools/seed/embed_std.py"), "--check"], check=True)
    # If standard imports fall back to project paths, these traps fail the build.
    (work / "std").mkdir()
    for name in ("iter.yv", "collections.yv", "std/iter.yv", "std/collections.yv"):
        (work / name).write_text("must not be parsed\n", encoding="utf-8")
    for name in ("consumer.yv", "standalone.yv"):
        shutil.copyfile(HERE / name, work / name)
    positive(yavo, work, gcc, "consumer.yv", b"3 8 1 3 3 3 3 3\n",
             [("iter.firstWhere", "unknown"), ("iter.nextAdjacent", "no_alloc"),
              ("collections.firstAdjacentDuplicate", "no_alloc")], ["consumer.yv"])
    positive(yavo, work, gcc, "standalone.yv", b"8 4\n",
             [("std/collections.firstAdjacentDuplicate", "no_alloc")], ["standalone.yv"])
    # A user module importing the same built-in source must see the same type.
    (work / "helper.yv").write_text("""use std/iter
pub fn head(items: []int, pos: inout Cursor) -> ?[]int of items {
    return iter.nextAdjacent(items, &pos)
}
""", encoding="utf-8")
    (work / "project.yv").write_text("""use std/iter
use helper
fn main() {
    let values = [3, 5, 8]
    var pos = Cursor{}
    let a = helper.head(values, &pos) ?? return
    let b = iter.nextAdjacent(values, &pos) ?? return
    println("${a[0]} ${b[1]} ${pos.offset}")
}
""", encoding="utf-8")
    positive(yavo, work, gcc, "project.yv", b"3 8 2\n", [("helper.head", "no_alloc")],
             ["project.yv", "helper.yv"])

    def reject(name, src, expected, line):
        path = work / (name + ".yv")
        path.write_text(src, encoding="utf-8")
        data = json.loads(run(yavo, "check", path, "--json", work=work, rc=1))
        errors = [(Path(e["file"]).name, e["code"], e["line"]) for e in data["diagnostics"]
                  if e["severity"] == "ERROR"]
        if errors != [(path.name, expected, line)]:
            raise AssertionError((name, data))
        print(name, expected, line)

    reject("alias", "use std/iter\nuse iter\nfn main() {}\n", "E0011", 2)
    reject("aliasReverse", "use collections\nuse std/collections\nfn main() {}\n", "E0011", 1)
    reject("notExported", """use std/iter
fn main() { println(iter.missing(1)) }
""", "E0010", 2)
    reject("badSignature", """use std/iter
fn nope(n: int) -> int { return n }
fn main() {
    let values = [1]
    println(iter.firstWhere(values, nope) ?? -1)
}
""", "E0001", 5)
    reject("borrow", """use std/collections
fn main() {
    var values = [1, 2, 2]
    let result = collections.firstAdjacentDuplicate(values[1..3]) ?? return
    values.push(7)
    println(result[0])
}
""", "E0102", 5)
    reject("notTransitive", """use std/collections
fn main() {
    let values = [2, 2]
    let pair = collections.firstAdjacentDuplicate(values) ?? return
    println(iter.firstWhere(pair, (n) => n > 0) ?? -1)
}
""", "E0010", 5)
    print("std01 passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="std01-") as folder:
        check(args.compiler.resolve(), Path(folder).resolve(), args.sanitize_cc)

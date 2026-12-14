"""iter01: isolated users of the actual iter and adjacent modules."""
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
CASES = {
    "first": (
        b"visit 2\nvisit 5\n5\n2\n5\n9\n5\n3\n9\n",
        {"iter.firstWhere": ("unknown", True), "above": ("unknown", True),
         "formatted": ("may_alloc", True)},
    ),
    "windows": (
        b"eof 0\neof 0\nstop 1\n2 2 5 2 5 9 at 2\neof 3\n2 9 12\n7\n",
        {"iter.nextAdjacent": ("no_alloc", False), "adjacent.next": ("no_alloc", False)},
    ),
}


def run(*args, work, rc=0, output=None):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    result = subprocess.run(args, cwd=work, capture_output=True, timeout=300, env=env)
    if result.returncode != rc or result.stderr or (output is not None and result.stdout != output):
        raise AssertionError((result, rc, output))
    return result.stdout


def rejections(yavo, work):
    def reject(name, code, source, reason=""):
        path = work / (name + ".yv")
        text = "use iter\n" + source
        line, = [i for i, s in enumerate(text.splitlines(), 1) if s.endswith("// error")]
        path.write_text(text, encoding="utf-8")
        report = json.loads(run(yavo, "check", path, "--json", work=work, rc=1))
        errors = [d for d in report["diagnostics"] if d["severity"] == "ERROR"]
        actual = [(Path(d["file"]).name, d["code"], d["line"]) for d in errors]
        if actual != [(path.name, code, line)] or reason not in errors[0]["message"]:
            raise AssertionError((name, code, line, reason, errors))
        print(name, code, line)

    reject("signature", "E0001", """fn bad(n: int) -> int { return n }
fn main() {
    let items = [2, 5]
    println(iter.firstWhere(items, bad) ?? -1) // error
}
""")
    (work / "checks.yv").write_text("pub fn positive(n: int) -> bool { return n > 0 }\n", encoding="utf-8")
    reject("qualified", "U0001", """use checks
fn main() {
    let items = [2, 5]
    println(checks.positive(2))
    println(iter.firstWhere(items, checks.positive) ?? -1) // error
}
""")
    reject("forward", "U0001", """fn relay(items: []int, f: fn(int) -> bool) -> ?int {
    return iter.firstWhere(items, f) // error
}
fn main() {}
""")
    reject("store", "U0001", """fn keep(f: fn(int) -> bool) {
    let _ = f // error
}
fn main() {}
""")
    reject("thread", "U0001", """fn main() {
    let items = [2, 5]
    let limit = [4]
    scope {
        let _ = spawn iter.firstWhere(items, (n) => n > limit[0]) // error
    }
}
""", "callback cannot cross a spawn boundary")
    reject("writeCapture", "E0014", """fn main() {
    let items = [2, 5]
    var limit = [4]
    println(iter.firstWhere(items, (n) => {
        limit.push(n) // error
        return n > limit[0]
    }) ?? -1)
}
""")
    reject("moveCapture", "E0401", """fn consume(v: sink Vec[int]) -> bool { return v.len() > 0 }
fn main() {
    let items = [2, 5]
    let limit = [4]
    println(iter.firstWhere(items, (n) => consume(limit)) ?? -1) // error
}
""")

    for label, source in (("direct", "owner"), ("slice", "owner[1..4]")):
        for op, action in (("Write", "owner.push(7)"), ("Move", "consume(owner)")):
            reject(label + op, "E0102", f"""use adjacent
fn consume(v: sink Vec[int]) {{ println(v.len()) }}
fn main() {{
    var owner = [0, 2, 5, 9]
    var pos = Cursor{{}}
    let pair = iter.nextAdjacent({source}, &pos) ?? return
    {action} // error
    println(pair[1])
}}
""")
    reject("wrongOrigin", "E0303", """use adjacent
fn wrong(items: []int, pos: inout Cursor) -> ?[]int of pos {
    return iter.nextAdjacent(items, &pos) // error
}
fn main() {}
""")


def check(yavo, gcc, work):
    for module in ("iter.yv", "adjacent.yv"):
        shutil.copyfile(APP / module, work / module)
    for name, (expected, effects) in CASES.items():
        entry = work / (name + ".yv")
        shutil.copyfile(HERE / entry.name, entry)
        report = json.loads(run(yavo, "check", entry, "--json", work=work))
        if report["diagnostics"]:
            raise AssertionError(report)
        for subject, effect in effects.items():
            info = json.loads(run(yavo, "allocations", subject, "--file", entry, "--json", work=work))
            if (info["status"], info["has_unknown"]) != effect:
                raise AssertionError((subject, effect, info))
            print(subject, *effect)
        for flags in ((), ("--release",)):
            run(yavo, "run", entry, *flags, work=work, output=expected)
        if gcc:
            c = work / (name + ".c")
            binary = work / (name + "-asan")
            run(yavo, "emit-c", entry, "-o", c, work=work)
            run(gcc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
                "-fsanitize=address,undefined", "-DYV_ALLOC_CHECK", "-I", ROOT / "compiler/runtime",
                c, "-o", binary, work=work)
            run(binary, work=work, output=expected)
        print(name, "Debug + Release" + (" + ASan/UBSan" if gcc else ""), flush=True)
    rejections(yavo, work)
    print("iter01 passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize-cc", help="Linux only: use GCC for ASan/UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yavo-iter01-") as folder:
        check(args.compiler.resolve(), args.sanitize_cc, Path(folder).resolve())

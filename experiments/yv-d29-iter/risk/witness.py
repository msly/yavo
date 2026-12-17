"""Reproduce D29's compatibility decision on the unchanged D28 compiler."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


BASE = "1d83a2a12a4f4b19b95c9d4fb8e521aafc77cf88"
ROOT = Path(__file__).resolve().parents[3]
INFER = ("E0001", "cannot infer every type argument; write explicit type arguments")


def frozen(path):
    return subprocess.check_output(["git", "show", BASE + ":" + path], cwd=ROOT, text=True)


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(old)
    return source.replace(old, new)


def witnesses(run):
    # The exact D28 std modules live beside the consumer as ordinary local
    # imports. Vary only the algorithm signatures, not inference or codegen.
    base = frozen("std/iter.yv")
    adjacent = replace_once(base, "nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int",
                            "nextAdjacent[T](items: []T, pos: inout Cursor) -> ?[]T")
    old = frozen("std/collections.yv").replace("use std/iter", "use iter")
    duplicate = replace_once(old, "firstAdjacentDuplicate(items: []int) -> ?[]int",
                             "firstAdjacentDuplicate[T: Eq](items: []T) -> ?[]T")
    modules = {"iter.yv": base, "collections.yv": old}
    candidate = {"iter.yv": adjacent, "collections.yv": duplicate}
    cases = [
        ("named", "", "ids"),
        ("bound-view", "", "view"),
        ("slice", "", "ids[0..2]"),
        ("qualified", "use foo", "foo.view(ids)"),
        ("generic", "fn viewOf[T](xs: []T) -> []T of xs { return xs }", "viewOf(ids)"),
        ("nested-explicit", "fn viewOf[T](xs: []T) -> []T of xs { return xs }", "viewOf[int](ids)"),
        ("method", """struct Table {
    ids: Vec[int]
    fn window(self) -> []int of self { return self.ids[0..2] }
}""", "table.window()"),
    ]
    for case, header, arg in cases:
        table = "    let table = Table{ids: [1, 2]}\n" if case == "method" else ""
        text = f"""use iter
{header}
fn main() {{
    let ids = [1, 2]
    let view = ids[0..2]
{table}    var pos = Cursor{{}}
    if let w = iter.nextAdjacent({arg}, &pos) {{ println(w[0]) }}
}}
"""
        run(case + "/original", text, modules)
        run(case + "/inferred", text, candidate, None if case in ("named", "bound-view") else INFER)
        run(case + "/explicit", text.replace("nextAdjacent(", "nextAdjacent[int]("), candidate)

    empty = """use iter
fn main() {
    var p = Cursor{}
    if let w = iter.nextAdjacent([], &p) { println(w.len()) }
}
"""
    run("empty-literal/original", empty, modules,
        ("E0001", "cannot infer the element type of an empty vector"))
    run("empty-literal/inferred", empty, candidate, INFER)
    history = frozen("experiments/abstractions-2026-12-14/collections01/duplicates.yv")
    history = replace_once(history, "use adjacent\n", "")  # Cursor moved into iter before RC2.
    run("collections01/original", history, modules)
    run("collections01/generic-window", history, {"iter.yv": adjacent, "collections.yv": old})
    run("collections01/generic-duplicate", history, candidate, INFER)
    run("collections01/explicit", history.replace("Duplicate(owner[", "Duplicate[int](owner["), candidate)

    callback = replace_once(base, "firstWhere(items: []int, predicate: fn(int) -> bool) -> ?int",
                            "firstWhere[T: Copy](items: []T, predicate: fn(T) -> bool) -> ?T of items")
    actual = frozen("experiments/abstractions-2026-12-14/std01/consumer.yv")
    actual = actual.replace("use std/{iter, collections}", "use iter\nuse collections")
    run("callback/original", actual, modules)
    run("callback/generic", actual, {**modules, "iter.yv": callback},
        ("U0001", "callbacks require an ordinary read-only parameter of a nongeneric top-level function"))
    extract = """fn pick[T](xs: []T) -> ?T of xs {
    for x in xs { return some(x) }
    return none
}
fn main() {
    let ids = ["alpha".toString()]
    if let w = pick(ids) { println(w.len()) }
}
"""
    run("copy/int", extract.replace('["alpha".toString()]', '[1]').replace("w.len()", "w"), {})
    run("copy/String", extract, {}, ("E0001", "expected ?String, found ?&String"))
    run("copy/String-bound", extract.replace("pick[T]", "pick[T: Copy]"), {},
        ("E0001", "type 'String' does not satisfy the bound 'Copy'"))

    # A tuple satisfies the bound without providing the == operator. A
    # non-Eq struct serves as a control for *failure* of the bound itself.
    run("tuple/bound-only", """fn size[T: Eq](items: []T) -> int { return items.len() }
fn main() { let ids = [(1, 2), (1, 2)]
    println(size(ids))
}
""", {})
    for name, header, items, expected in [
        ("str", "", '["alpha", "alpha"]', None),
        ("String", "", '["alpha".toString(), "alpha".toString()]', None),
        ("key", """struct Key: Eq {
    n: int
    fn eq(self, other: &Key) -> bool { return self.n == other.n }
}""", "[Key{n: 2}, Key{n: 2}]", None),
        ("plain", "struct Item { n: int }", "[Item{n: 2}, Item{n: 2}]",
         ("E0501", "type 'Item' does not satisfy the bound 'Eq'")),
        ("tuple", "", "[(1, 2), (1, 2)]",
         ("E0501", "this aggregate does not implement the required comparison")),
    ]:
        run("duplicate/" + name, f"""use collections
{header}
fn main() {{
    let ids = {items}
    if let w = collections.firstAdjacentDuplicate(ids) {{ println(w.len()) }}
}}
""", candidate, expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path, help="D28 compiler, not a future compiler with extended inference")
    parser.add_argument("scratch", type=Path, help="existing parent of a new temporary fixture directory")
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    stats = os.statvfs(args.scratch)
    if stats.f_bavail * stats.f_frsize < 3_000_000_000 + 16 * 1024**2 or stats.f_favail < 150_016:
        raise SystemExit("insufficient fixture headroom")
    with tempfile.TemporaryDirectory(dir=args.scratch) as d:
        out = Path(d)
        (out / "foo.yv").write_text("pub fn view(xs: []int) -> []int of xs { return xs }\n")

        def run(name, source, modules, expected=None):
            (out / "main.yv").write_text(source)
            for key, text in modules.items():
                (out / key).write_text(text)
            results = []
            c = out / "probe.c"
            c.unlink(missing_ok=True)
            for argv in [["check", "main.yv", "--json"], ["emit-c", "main.yv", "-o", "probe.c"]]:
                results.append(subprocess.run([compiler, *argv], cwd=out, capture_output=True,
                                              text=True, timeout=30))
            check, emit = results
            info = json.loads(check.stdout)
            diag = info["diagnostics"]
            codes = [(x["code"], x["message"]) for x in diag]
            status = int(expected is not None)
            if (check.returncode, emit.returncode) != (status, status) or codes != ([expected] if expected else []):
                raise AssertionError((name, check, emit))
            if expected:
                err = diag[0]
                message = "{file}:{line}:{column}: {code}: {message}".format(**err)
                if message not in emit.stderr or c.exists():
                    raise AssertionError((name, message, emit))
            elif not c.is_file() or not c.stat().st_size:
                raise AssertionError((name, "missing C"))
            print(json.dumps({"case": name, "check": check.returncode, "emit-c": emit.returncode,
                              "diagnostic": message if expected else None, "sources": info["sources"]}))

        witnesses(run)


if __name__ == "__main__":
    main()

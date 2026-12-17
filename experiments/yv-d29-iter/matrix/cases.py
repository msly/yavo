"""Frozen D28 client programs and D29 generic probes. No library substitutions here."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(body, declarations=""):
    lines = ["use std/iter", declarations, "fn main() {", "    var p = Cursor{}"]
    return "\n".join(lines + ["    " + line for line in body.splitlines()] + ["}", ""])


def calls(xs, arg="ids", types="", cursor="&p", operation=""):
    lines = [xs, f"let pair = iter.nextAdjacent{types}({arg}, {cursor}) ?? return"]
    if operation:
        lines.append(operation)
    lines.append("println(pair[0])")
    return main("\n".join(lines))


def cases():
    # None denotes a successful compilation, never a wildcard.
    yield "cursors", (HERE / "cursors.yv").read_text(), None, None, "8:13 13:21 8:13 2:1\n21:34 3\n6\n"
    yield "strings", (HERE / "strings.yv").read_text(), "E0001", None, "上海->南京 南京->合肥\n上海 4\n"
    yield "query", (HERE / "query.yv").read_text(), "E0001", None, "q:one->二\nq:二->two\nlang:en->zh\n二 1 6\n"
    yield "direct-slice", (HERE / "direct-slice.yv").read_text(), None, None, "4\n"
    ints = "var ids = [3, 4, 5]"
    words = 'var ids = ["a".toString(), "b".toString()]'
    batch = "struct Batch { ids: Vec[int] }"
    for name, decl, arg, output in [
        ("vector", ints, "ids", "3\n"),
        ("group", ints, "((ids))", "3\n"),
        ("bound-slice", ints + "\nlet view = ids[1..3]", "view", "4\n"),
        ("field", "let b = Batch{ids: [3,4,5]}", "b.ids", "3\n"),
        ("index", "let rows: Vec[Vec[int]] = [[3,4,5]]", "rows[0]", "3\n"),
        ("index-field", "let rows = [Batch{ids: [3,4,5]}]", "rows[0].ids", "3\n"),
        ("slice-empty", ints, "ids[0..0]", ""),
        ("slice-single", ints, "ids[2..3]", ""),
        ("slice-end", ints, "ids[1..ids.len()]", "4\n"),
        ("slice-view", ints + "\nlet view = ids[0..3]", "view[1..3]", "4\n"),
        ("slice-field", "let b = Batch{ids: [3,4,5]}", "b.ids[1..3]", "4\n"),
        ("slice-index", "let rows: Vec[Vec[int]] = [[3,4,5]]", "rows[0][1..3]", "4\n"),
        ("slice-twice", ints, "ids[1..3][0..2]", "4\n"),
    ]:
        body = decl + f"\nif let pair = iter.nextAdjacent({arg}, &p) {{ println(pair[0]) }}"
        yield name, main(body, batch), None, None, output

    yield "explicit-int", calls(ints, types="[int]"), "E0001", None, "3\n"
    yield "explicit-slice", calls(ints, "ids[1..3]", "[int]"), "E0001", None, "4\n"
    wrapper = """fn window[T](items: []T, pos: inout Cursor) -> ?[]T of items {
    return iter.nextAdjacent(items, &pos)
}"""
    body = words + "\nlet pair = window(ids, &p) ?? return\nprintln(pair[0])"
    yield "generic-wrapper", main(body, wrapper), "E0001", None, "a\n"

    for name, source, before, after in [
        ("push-int", calls(ints, operation="ids.push(6)"), "E0102", "E0102"),
        ("push-origin", calls(ints + "\nlet view = ids[0..2]", "view", operation="ids.push(6)"), "E0102", "E0102"),
        ("immutable-view", calls(ints, operation="pair[0] = 77"), "E0014", "E0014"),
        ("missing-inout", calls(ints, cursor="p"), "E0001", "E0001"),
        ("empty-literal", calls("", "[]"), "E0001", "E0001"),
        ("temporary", calls("", "[1, 2]"), "E0305", "E0305"),
        ("explicit-empty-literal", calls("", "[]", "[int]"), "E0001", "E0001"),
        ("wrong-element", calls(ints, types="[String]"), "E0001", "E0001"),
        ("wrong-arity", calls(ints, types="[int, int]"), "E0001", "E0001"),
        ("push-string", calls(words, operation='ids.push("c".toString())'), "E0001", "E0102"),
        ("write-string", calls(words, types="[String]", operation='ids[0] = "c".toString()'), "E0001", "E0102"),
        ("move-owner", calls(words, operation="let moved = ids"), "E0001", "E0102"),
        ("element-alias", main(words + """
let pair = iter.nextAdjacent(ids, &p) ?? return
let alias = pair[0]
ids.push("z".toString())
println(alias)"""), "E0001", "E0102"),
        ("wrong-origin", """use std/iter
fn wrong(a: []String, b: []String, pos: inout Cursor) -> ?[]String of b {
    return iter.nextAdjacent(a, &pos)
}
fn main() {}
""", "E0001", "E0303"),
    ]:
        yield name, source, before, after, None

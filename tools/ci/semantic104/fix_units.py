"""Derive the eight edit vectors solely from the immutable original Rust test excerpt."""
import json
import re

ORIGINAL_TEST = "edits_use_original_utf8_offsets_and_reject_ambiguous_ranges"
ORIGINAL_PATH = "compiler/src/fix.rs"
ORIGINAL_SHA256 = "1170ca66e4cbea997eb5ac3faa966fab0c07ebcf048998a796904afdef5dae78"
EXCERPT = "tools/ci/rust-retirement-originals/source-units/fix.tests.txt"
EXCERPT_SHA256 = "cffc45e57ada59e8c4a1fe3a41f68127099634efa3ef73ddd2395bf34b40b4b8"
EXCERPT_START, EXCERPT_END = 12821, 16646
MODULES = ("selfhost/fix_edits.yv", "selfhost/digest.yv", "selfhost/support.yv")


def vectors(text):
    body = text.split("fn " + ORIGINAL_TEST + "() {", 1)[1].split("\n    }", 1)[0]
    literal = r'"(?:[^"\\]|\\.)*"'
    rows = []
    for line in body.splitlines():
        if not line.strip():
            continue
        found = re.search(r"apply_edits\((" + literal + r"), &\[(.*?)\]\)", line)
        if found is None:
            raise ValueError("original edit assertion is not a frozen literal vector")
        source = json.loads(found[1])
        edits = []
        for item in re.finditer(r"edit\((\d+),\s*(\d+),\s*(" + literal + r")\)", found[2]):
            edits.append({"start": int(item[1]), "end": int(item[2]), "replacement": json.loads(item[3])})
        if not edits:
            raise ValueError("original edit vector is empty")
        tail = line[found.end():]
        expected = re.fullmatch(r"\.unwrap\(\),\s*(" + literal + r")\);", tail.strip())
        if expected is not None:
            result = {"kind": "ok", "text": json.loads(expected[1])}
        elif tail.strip() == ".is_err());":
            result = {"kind": "error"}
        else:
            raise ValueError("unknown original edit result assertion")
        rows.append({"id": len(rows), "source": source, "edits": edits, "expected": result,
                     "original_assertion": line.strip()})
    if len(rows) != 8:
        raise ValueError("all eight original edit assertions required")
    return rows


HEADER = '''use std/os
use fix_edits

fn proposal(edits: Vec[fix_edits.RepairEdit]) -> fix_edits.RepairProposal {
    var copied: Vec[fix_edits.RepairEdit] = []
    for e in edits { copied.push(fix_edits.edit(e.start, e.end, e.replacement)) }
    return fix_edits.RepairProposal{code: "unit".toString(), start: 0, id: "unit".toString(),
        title: "original unit".toString(), automatic: false, impact: "original unit".toString(),
        preconditions: ["original byte vector".toString()], edits: copied}
}

fn accepted(source: str, edits: Vec[fix_edits.RepairEdit], expected: str, index: int) {
    let result = fix_edits.apply(source, [proposal(edits)]) catch _ { os.exit(11) }
    if result != expected { os.exit(12) }
    println("ok:${index}")
}

fn rejected(source: str, edits: Vec[fix_edits.RepairEdit], index: int) {
    let _result = fix_edits.apply(source, [proposal(edits)]) catch _ {
        println("err:${index}")
        return
    }
    os.exit(13)
}

fn main() {
'''


def harness(rows):
    quoted = lambda value: json.dumps(value, ensure_ascii=False)
    lines = [HEADER]
    for row in rows:
        edits = "[" + ", ".join("fix_edits.edit(" + str(e["start"]) + ", " + str(e["end"]) + ", " +
                                  quoted(e["replacement"]) + ")" for e in row["edits"]) + "]"
        args = [quoted(row["source"]), edits]
        if row["expected"]["kind"] == "ok":
            function = "accepted"
            args.append(quoted(row["expected"]["text"]))
        else:
            function = "rejected"
        args.append(str(row["id"]))
        lines.append("    " + function + "(" + ", ".join(args) + ")\n")
    lines.append("}\n")
    return "".join(lines).encode("utf-8")


def expected_stdout(rows):
    return "".join(("ok:" if row["expected"]["kind"] == "ok" else "err:") + str(row["id"]) + "\n" for row in rows)

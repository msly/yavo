#!/usr/bin/env python3
"""D31: split mixed producer calls so an early E0001 cannot mask later probes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[3]
D30 = runpy.run_path(str(ROOT / "experiments/yv-d30-slice/audit/check.py"))
WRAP = ROOT / "experiments/yv-d29-iter/alloc/wrap.c"
PRELUDE = """use iter
struct Entry { label: String }
struct Table[T] {
    items: Vec[T]
    fn window(self) -> []T of self {
        println("receiver")
        return self.items[0..2]
    }
}
fn optional(items: []Elem, present: bool) -> ?[]Elem of items {
    println("lhs")
    if present { return items }
    return none
}
fn other[T](items: []T) -> []T of items {
    println("rhs")
    return items
}
fn choose[T, U](items: []T, key: U) -> []T of items {
    println("two")
    return items
}
fn touch() -> bool {
    println("key")
    return true
}
"""


def cases(ty):
    def value(n):
        return str(n) if ty == "int" else f'Entry{{label: "row{n}".toString()}}'

    pre = PRELUDE.replace("Elem", ty)
    lhs = "optional(owner.window(), true) ?? other(alt)"
    rhs = lhs.replace("true", "false")
    two = f"choose[{ty}, bool](owner.window(), touch())"
    for name, expr, trace in [
        ("named", "alt", "11"),
        ("some", lhs, "receiver lhs 5"),
        ("none", rhs, "receiver lhs rhs 11"),
        # Same cursor: inner succeeds and advances once; outer has no remaining pair.
        ("nested", "iter.nextAdjacent(alt, &pos) ?? other(alt)", ""),
        ("method", "owner.window()", "receiver 5"),
        ("multi", two, "receiver key two 5"),
    ]:
        text = pre + f"""fn main() {{
    var owner = Table[{ty}]{{items: [{value(3)}, {value(5)}]}}
    var alt = [{value(9)}, {value(11)}]
    var pos = Cursor{{}}
    println("D31_BEGIN")
    if let pair = iter.nextAdjacent({expr}, &pos) {{
        println(pair[1]{'.label' if ty == 'Entry' else ''})
    }}
    assert(pos.offset == 1)
    println("D31_END")
    owner.items.push({value(13)})
    alt.push({value(15)})
}}
"""
        events = ["row" + t if ty == "Entry" and t.isdigit() else t for t in trace.split()]
        yield name, text, "OK", "\n".join(["D31_BEGIN", *events, "D31_END", ""])
        # Both putative sources of ?? must stay protected even when one branch is lazy.
        targets = {"named": ["alt"], "nested": ["alt"], "method": ["owner.items"], "multi": ["owner.items"]}
        for target in targets.get(name, ["owner.items", "alt"]):
            write = f"        {target}.push({value(13)})\n"
            yield name + "-" + target, text.replace("        println(pair", write + "        println(pair"), "E0102", None
    for name, expr in [("optional", "optional(xs, true) ?? ys"),
                       ("multi", f"choose[{ty}, bool](xs, true)")]:
        yield name + "-escape", pre + f"""fn wrong(xs: []{ty}, ys: []{ty}, pos: inout Cursor) -> ?[]{ty} of ys {{
    return iter.nextAdjacent({expr}, &pos)
}}
fn main() {{}}
""", "E0303", None


def measure(wd, expected):
    src = (wd / "main.c").read_text()
    assert "yv_box_alloc(" not in src and "yv_string_clone(" not in src
    assert src.count("D31_BEGIN") == src.count("D31_END") == 1
    lines = ["extern void d29_alloc_start(void), d29_alloc_stop(void), d29_alloc_control(void);"]
    for line in src.splitlines():
        if "D31_BEGIN" in line:
            lines.append("d29_alloc_start();")
        if "D31_END" in line:
            # The D29 counters are cumulative: require 0 first, then 1 after one injected malloc.
            lines.append("d29_alloc_stop(); d29_alloc_start(); d29_alloc_control(); d29_alloc_stop();")
        lines.append(line)
    (wd / "measured.c").write_text("\n".join(lines) + "\n")
    env = {**os.environ, "TMPDIR": str(wd)}
    sp.run(["gcc", "-std=c17", "-O0", "-D_GNU_SOURCE", "-DYV_ALLOC_CHECK", "-fno-strict-aliasing",
            "-I", ROOT / "compiler/runtime", "measured.c", WRAP, "-Wl,--wrap=malloc", "-Wl,--wrap=calloc",
            "-Wl,--wrap=realloc", "-pthread", "-lm", "-o", "probe"], cwd=wd, env=env, check=True, timeout=30)
    out = sp.run(["./probe"], cwd=wd, env=env, capture_output=True, text=True, check=True, timeout=10)
    assert out.stdout == expected, (expected, out.stdout)
    assert out.stderr == "malloc=0 calloc=0 realloc=0\nmalloc=1 calloc=0 realloc=0\n", out.stderr
    return dict(trace=out.stdout, measured_and_control=out.stderr.splitlines(), clone=0, box=0)


def main():
    if not __debug__:
        raise RuntimeError("do not disable assertions")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("compiler", type=Path)
    p.add_argument("--scratch", required=True, type=Path)
    a = p.parse_args()
    exe, scratch = [v.resolve(strict=True) for v in (a.compiler, a.scratch)]
    D30["budget"](scratch)
    base = (ROOT / "std/iter.yv").read_text()
    overlay = base.replace("nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int",
                           "nextAdjacent[T](items: []T, pos: inout Cursor) -> ?[]T")
    sha = lambda data: hashlib.sha256(data).hexdigest()
    assert sha(base.encode()) == "b6fb6e7f8b4fb13cd39048d890206a2505232792f33d89deafd862b3c23951e1"
    assert sha(overlay.encode()) == "90cce1734d9644078d8528d8f971613aaf7bd339ee3cc9cc0b0ea594e083002b"
    results, failures = {}, []
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        wd = Path(tmp)
        for ty in ("int", "Entry"):
            for name, text, code, trace in cases(ty):
                key = ty + "/" + name
                rec = results[key] = {}
                explicit = text.replace("nextAdjacent(", f"nextAdjacent[{ty}](", 1)
                for arm, lib, src in [("original", base, text), ("inferred", overlay, text),
                                      ("explicit_control", overlay, explicit)]:
                    if arm == "original" and ty != "int":
                        continue
                    test = rec[arm] = D30["run"](wd, exe, src, lib, None)
                    if test["code"] != code:
                        failures.append(key + "/" + arm)
                    elif code == "OK":
                        test.update(measure(wd, trace))
                    elif arm == "inferred" and "original" in rec and test["diagnostic"] != rec["original"]["diagnostic"]:
                        failures.append(key + "/diagnostic")
    print(json.dumps(dict(compiler=sha(exe.read_bytes()), original=sha(base.encode()), overlay=sha(overlay.encode()),
                          cases=results, failures=failures), indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

"""Exercise the ordinary CLI; no compiler checkout or test-only frontend needed."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
EXPECTED = b"""message 4 4 4 415
repeat 3 0 3 264
eof 0 0 0
read -1 2 2 186
write -2 2 1 89
stall -3 1 0
"""


def require(ok, detail):
    if not ok:
        raise SystemExit(detail)


def check_c(text):
    # Do not grep the entire translation unit: the compiler also emits unused
    # interface clone/drop thunks. Only concrete sh_fn bodies are relevant here.
    bodies = {}
    for block in re.split(r"(?m)^(?:static |int main\()", text):
        signature = re.match(r"\w+ (sh_fn_\d+)\([^;\n]*\)\s*\{", block)
        if signature:
            bodies[signature[1]] = block[signature.end():]
    pairs = []
    for body in bodies.values():
        require(not re.search(r"sh_dyn_|sh_vtable_|(?:\.|->)vt\b|yv_box_alloc", body),
                "unexpected boxing or dynamic dispatch in a concrete function")
        if "for (;;)" in body:
            calls = re.findall(r"\b(sh_fn_\d+)\(", body)
            require(len(calls) == 2 and all(name in bodies for name in calls), "expected direct read/write")
            pairs.append(calls)
    require(len(pairs) == 2 and pairs[0][0] != pairs[1][0] and pairs[0][1] == pairs[1][1],
            "expected two concrete readers calling a shared concrete writer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    cc = parser.parse_args().compiler.resolve(strict=True)

    def run(*args, code=0):
        result = subprocess.run([cc, *args], cwd=HERE, timeout=240, stdin=subprocess.DEVNULL,
                                env=dict(os.environ, YAVO_ALLOC_CHECK="1"), capture_output=True)
        require(result.returncode == code and not result.stderr,
                f"{args}: exit {result.returncode}; stderr={result.stderr[:1000]!r}")
        return result.stdout

    for mode in ([], ["--release"]):
        require(run("run", "main.yv", *mode) == EXPECTED, f"output mismatch for {mode}")
    bad = json.loads(run("check", "reject_missing_reader.yv", "--json", code=1))
    diagnostic = bad["diagnostics"][0]
    require(diagnostic["code"] == "E0001" and "Reader" in diagnostic["message"]
            and "Lookalike" in diagnostic["message"], "expected unsatisfied Reader bound")

    report = json.loads(run("allocations", "main", "--file", "main.yv", "--json"))
    require(report["status"] == "no_alloc" and report["has_unknown"] is False, "expected no_alloc")
    with tempfile.TemporaryDirectory(prefix="yavo interface copy ") as tmp:
        c = Path(tmp) / "main.c"
        run("emit-c", "main.yv", "-o", c)
        check_c(c.read_text(encoding="utf-8"))
    print("interface-copy: Debug/Release, E0001, no_alloc and static C dispatch passed")


if __name__ == "__main__":
    main()

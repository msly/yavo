#!/usr/bin/env python3
"""Cross-check D28 vs D29. Exit 2 means at least one previously valid client was rejected."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from cases import cases, HERE


def digest(b):
    return hashlib.sha256(b).hexdigest()


def window(c):
    # This C backend emits generic clone helpers even for uncalled operations.
    # Check the actual optional-slice-returning function, not helper definitions.
    bodies = []
    for m in re.finditer(r"^static sh_optional_\d+ sh_fn_\d+\(yv_vec [^;\n]+\)\n\{", c, re.M):
        i = m.end()
        depth = 1
        while depth:
            depth += int(c[i] == "{") - int(c[i] == "}")
            i += 1
        body = c[m.start():i]
        if "yv_vec_slice(" in body:
            bodies.append(body)
    assert len(bodies) == 1, bodies
    body = bodies[0]
    assert body.count("yv_vec_slice(") == 1 and ".val = " in body, body
    assert not re.search(r"clone|alloc|box|memcpy|memmove|sh_drop|yv_vec_at", body, re.I), body
    assert not re.search(r"\bsh_fn_\d+\(", body.split("\n", 1)[1]), body
    return body


def exercise(compiler, wd, name, source, expected, output, detect_regression):
    def run(*argv):
        p = subprocess.run(argv, cwd=wd, capture_output=True, stdin=subprocess.DEVNULL, timeout=45,
                           env={**os.environ, "TMPDIR": str(wd)})
        return p.returncode, p.stdout, p.stderr

    entry = "main.yv"
    (wd / entry).write_bytes(source)
    c = wd / "out.c"
    c.unlink(missing_ok=True)
    plain = run(compiler, "check", entry)
    machine = run(compiler, "check", entry, "--json")
    emit = run(compiler, "emit-c", entry, "-o", "out.c")
    diag = json.loads(machine[1])
    assert diag["source_sha256"] == digest(source) and not machine[2], (name, machine)
    row = dict(source_sha256=digest(source), json_sha256=digest(machine[1]))
    if machine[0]:
        assert machine[0] == 1 and len(diag["diagnostics"]) == 1, (name, machine)
        d = diag["diagnostics"][0]
        message = f"{entry}:{d['line']}:{d['column']}: {d['code']}: {d['message']}\n".encode()
        assert plain == emit == (1, b"", message) and not c.exists(), (name, plain, emit)
        assert d["file"] == entry and (detect_regression or d["code"] == expected), (name, expected, d)
        row.update(diagnostic=d, regression=detect_regression)
    else:
        assert expected is None and not diag["diagnostics"] and plain == emit == (0, b"", b""), (name, plain, emit)
        row.update(c_sha256=digest(c.read_bytes()))
        if name in ("cursors", "query", "strings"):
            row["window_c"] = window(c.read_text())
        built = run("cc", "-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK",
                    "-I", HERE.parents[2] / "compiler/runtime", "out.c", "-pthread", "-lm", "-o", "out")
        assert built == (0, b"", b""), (name, built)
        result = run("./out")
        assert result == (0, output.encode(), b""), (name, result)
        row["stdout"] = result[1].decode()
    return row


def main():
    if not __debug__:
        raise RuntimeError("Do not run with -O: assertions are required")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("--scratch", required=True, type=Path)
    p.add_argument("--overlay", type=Path, help="stage only the candidate library as a local module")
    args = p.parse_args()
    before, after = args.before.resolve(strict=True), args.after.resolve(strict=True)
    rows = {}
    regressions = []
    overlay = args.overlay.read_bytes() if args.overlay else None
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True)) as tmp:
        wd = Path(tmp)
        if overlay:
            (wd / "iter.yv").write_bytes(overlay)
        for name, src, old, new, output in cases():
            assert name not in rows
            baseline = exercise(before, wd, name, src.encode(), old, output, False)
            target = src.replace("use std/iter", "use iter", 1) if overlay else src
            candidate = exercise(after, wd, name, target.encode(), new, output, old is None)
            if candidate.get("regression"):
                regressions.append(name)
            rows[name] = dict(source=src, baseline=baseline, candidate=candidate)
    print(json.dumps(dict(before_sha256=digest(before.read_bytes()), after_sha256=digest(after.read_bytes()),
                          overlay_sha256=digest(overlay) if overlay else None, cases=len(rows),
                          regressions=regressions, rows=rows), indent=2, ensure_ascii=False))
    return 2 if regressions else 0


if __name__ == "__main__":
    raise SystemExit(main())

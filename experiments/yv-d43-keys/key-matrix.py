#!/usr/bin/env python3
"""Cross-check the D42 frontend/JIT-free C backend key contracts on Linux."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("yavo", type=Path)
ap.add_argument("runtime_headers", type=Path)
ap.add_argument("result", type=Path)
args = ap.parse_args()
yavo = str(args.yavo.resolve())
runtime = str(args.runtime_headers.resolve())

def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def called(argv, cwd):
    ran = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                         timeout=60, env=dict(os.environ, LC_ALL="C", TMPDIR=str(cwd)))
    clean = lambda text: text.replace(str(cwd), "$PROBE")
    return dict(argv=[Path(yavo).name if a == yavo else "$RUNTIME_HEADERS" if a == runtime else a
                      for a in argv], status=ran.returncode, stdout=clean(ran.stdout),
                stderr=clean(ran.stderr))

def source(container, ty, setup, key, query):
    if container == "Map":
        body = f"""    var items: Map[{ty}, int] = [:]
    items.set({key}, 10)
    items.set({key}, 20)
    assert(items.len() == 1 && items.has({query}))
    assert((items.getCopy({query}) ?? 0) == 20)
    assert((items.remove({query}) ?? 0) == 20 && items.len() == 0)
"""
    else:
        body = f"""    var items: Set[{ty}] = [:]
    items.add({key})
    items.add({key})
    assert(items.len() == 1 && items.has({query}))
    assert(items.remove({query}) && items.len() == 0)
"""
    return "fn main() {\n" + setup + body + '    println("OK")\n}\n'

def first_error(output):
    return next((d for d in json.loads(output)["diagnostics"] if d["severity"] == "ERROR"), None)

cases = [
    ("tuple", "(int, int)", "", "(1, 2)", "(1, 2)", "E0501"),
    ("bool", "bool", "", "true", "true", "U0001"),
    ("float", "f64", "", "1.0", "1.0", "E0501"),
    ("String", "String", "", '"key".toString()', '"key"', None),
    ("str", "str", '    let owner = "key".toString()\n    let key: str = owner[0..3]\n', "key", '"key"', None),
    ("Id", "Id[int]", "    var arena = Arena[int]{}\n    let key = arena.add(42)\n", "key", "key", None),
]
for ty, literal in [("int", "-23"), ("i8", "-128"), ("i16", "-32768"), ("i32", "-2147483648"),
                    ("i64", "-23"), ("byte", "255"), ("u8", "255"), ("u16", "65535"),
                    ("u32", "4294967295"), ("u64", "18446744073709551615")]:
    cases.append((ty, ty, f"    let key: {ty} = {literal}\n", "key", "key", None))

rows = []
args.result.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(prefix="key-probe-", dir=args.result.parent.resolve()) as folder:
    directory = Path(folder)
    for container in ("Map", "Set"):
        for name, ty, setup, key, query, expected in cases:
            src = source(container, ty, setup, key, query)
            (directory / "probe.yv").write_text(src)
            row = dict(container=container, key=name, source=src, expected_diagnostic=expected)
            row["check"] = checked = called([yavo, "check", "probe.yv", "--json"], directory)
            row["emit"] = emitted = called([yavo, "emit-c", "probe.yv", "-o", "probe.c"], directory)
            row["first_error"] = diagnostic = first_error(checked["stdout"])
            if expected:
                row["passed"] = (checked["status"] == emitted["status"] == 1 and
                                 diagnostic is not None and diagnostic["code"] == expected and
                                 expected in emitted["stderr"] and not (directory / "probe.c").exists())
            else:
                row["passed"] = False
                if checked["status"] == emitted["status"] == 0:
                    row["generated_c_sha256"] = sha(directory / "probe.c")
                    row["cc"] = cc = called(["gcc", "-std=c17", "-O2", "-I", runtime, "probe.c",
                                             "-lm", "-pthread", "-o", "probe"], directory)
                    if cc["status"] == 0:
                        row["run"] = run = called(["./probe"], directory)
                        row["passed"] = (run["status"], run["stdout"], run["stderr"]) == (0, "OK\n", "")
            rows.append(row)
            print(container, name, "PASS" if row["passed"] else "FAIL",
                  diagnostic and diagnostic["code"] or "", flush=True)
            for artifact in ("probe.c", "probe"):
                (directory / artifact).unlink(missing_ok=True)
passed = sum(row["passed"] for row in rows)
args.result.write_text(json.dumps(dict(compiler_sha256=sha(Path(yavo)), passed=passed, total=len(rows),
                                       cases=rows), indent=2) + "\n")
print(f"{passed}/{len(rows)}")
raise SystemExit(passed != len(rows))

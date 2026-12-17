"""Count JSON operations in temporary generated C. Not a timing or allocator benchmark."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
BASE = "be4898cb4f00de0db3414e79dd03f6e134b4bd23"
APP = "examples/ndjson-to-csv/main.yv"
COUNTS = ("values", "validate_strings", "root_keys", "key_find", "key_cmp",
          "decode_key", "decode_projected", "decoded_bytes", "span_growths", "byte_growths")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def instrument(work, names):
    # The bootstrap emitter numbers functions in source order. Fail closed
    # on emitter changes; do not use generated function numbers as a stable ABI.
    c = (work / "main.c").read_text()
    loc = re.findall(r'^    \{"[^"]*/(\w+\.yv)", (\d+)\},$', c, re.M)
    assert [name for name, _ in loc] == ["main.yv", "csv.yv", "json.yv"], loc
    defs = list(re.finditer(r"^static \w+ sh_fn_(\d+)\((.*)\)\n\{\n", c, re.M))
    assert [int(m[1]) for m in defs] == list(range(len(names)))
    decode = f"sh_fn_{names.index('decodeString')}("
    parts = [c[:defs[0].start()]]
    for i, (m, name) in enumerate(zip(defs, names)):
        part = c[m.end():defs[i+1].start() if i+1 < len(defs) else None]
        parts.append(m[0])
        if name == "scanString":
            flag = re.search(r", bool (v_\d+),", m[2])[1]
            parts.append(f"if (!{flag}) ++validate_strings;\n")
        if name in ("selectKey", "valueEnd"):
            parts.append("++root_keys;\n" if name == "selectKey" else "++values;\n")
        sites = {
            "project": [(decode, "decode_projected")],
            "valueEnd": [(decode, "decode_key"), ("yv_str_find(", "key_find")],
            "selectKey": [("yv_str_cmp(", "key_cmp")],
            "appendScalar": [("yv_vec_push_slot(", "decoded_bytes")],
            "scanString": [("yv_vec_push_slot(", "decoded_bytes")],
        }
        for call, counter in sites.get(name, []):
            # Each emitted call occupies its own statement, after any
            # short-circuit guard. Count only statements that actually ran.
            assert call in part or counter == "key_find", (name, call)
            part = "".join((f"++{counter};\n" if call in line else "") + line
                           for line in part.splitlines(keepends=True))
        parts.append(part)
    end = "return yv_rt_exit();"
    report = "".join(f'fprintf(stderr, "{k}=%llu\\n", {k});\n' for k in COUNTS)
    assert c.count(end) == 1
    code = "static unsigned long long " + ", ".join(COUNTS) + ";\n"
    (work / "main.c").write_text(code + "".join(parts).replace(end, report + end))
    # Last module is std/json. Count actual vector capacity changes, not
    # reserve/push calls: JsonSpan = two int64, decoder element = one byte.
    h = (ROOT / "compiler/runtime/yavo_rt.h").read_text()
    marker = "    void *p = realloc(*ptr, bytes);"
    assert h.count(marker) == 1
    note = f"""    if (line >= {loc[-1][1]}) {{
        if (elem == 2 * sizeof(int64_t)) ++span_growths;
        if (elem == 1) ++byte_growths;
    }}
"""
    (work / "yavo_rt.h").write_text(h.replace(marker, note + marker))


def run(work, compiler, root, inputs, cases):
    def source(path):
        return ((root / path).read_bytes() if root else
                subprocess.check_output(["git", "show", BASE + ":" + path], cwd=ROOT))

    # Use the same D8 compiler for both sets of source. Resolve only csv/json
    # to ordinary local copies (the stock binary embeds D8 modules).
    mods = {"main.yv": source(APP), "csv.yv": source("std/csv.yv"), "json.yv": source("std/json.yv")}
    result = {"sources": {k: sha(v) for k, v in mods.items()}, "counts": {}}
    old = b"use std/{io, os, json, csv}"
    assert mods["main.yv"].startswith(old)
    mods["main.yv"] = mods["main.yv"].replace(old, b"use std/{io, os}\nuse csv\nuse json", 1)
    names = []
    for name, data in mods.items():
        (work / name).write_bytes(data)
        names.extend(re.findall(r"^(?:pub )?fn (\w+)\(", data.decode(), re.M))
    subprocess.run([compiler, "emit-c", work / "main.yv", "-o", "main.c"], cwd=work, check=True)
    instrument(work, names)
    exe = work / "app"
    subprocess.run(["gcc", "-std=c17", "-O2", "-DYV_ALLOC_CHECK", "main.c", "-o", exe,
                    "-lm", "-pthread"], cwd=work, check=True)
    for name, case in cases.items():
        fixture = inputs / name
        assert sha(fixture.read_bytes()) == case["stdin"]
        with fixture.open("rb") as f:
            p = subprocess.run([exe, *case["args"]], stdin=f, capture_output=True, timeout=45,
                               env=dict(os.environ, YAVO_ALLOC_CHECK="1"))
        assert p.returncode == case["exit"] == 0 and sha(p.stdout) == case["stdout"], name
        pairs = [line.split("=") for line in p.stderr.decode().splitlines()]
        counts = {k: int(v) for k, v in pairs}
        assert tuple(counts) == COUNTS
        result["counts"][name] = counts
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("d8_compiler", type=Path)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--candidate-root", type=Path, default=ROOT)
    args = parser.parse_args()
    golden = args.candidate_root / "experiments/yv-d9-ndjson/bench/golden.json"
    cases = json.loads(golden.read_bytes())["scales"]
    compiler = args.d8_compiler.resolve(strict=True)
    out = {"compiler": sha(compiler.read_bytes()), "golden": sha(golden.read_bytes())}
    with tempfile.TemporaryDirectory() as tmp:
        assert shutil.disk_usage(tmp).free > 3 * 1024**3 + 16 * 1024**2
        for label, root in [("d8", None), ("d9", args.candidate_root)]:
            (Path(tmp) / label).mkdir()
            out[label] = run(Path(tmp) / label, compiler, root, args.inputs, cases)
    for name, old in out["d8"]["counts"].items():
        new = out["d9"]["counts"][name]
        for k in ("values", "validate_strings", "root_keys", "decode_key"):
            assert old[k] == new[k], (name, k)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

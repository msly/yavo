"""Strict JSON value/selection oracle. CLI: python3 check.py YAVO [--sanitize-cc gcc]."""
import argparse
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIELDS = ("x", "🍀", "z", "", "x", "a\nb")


def rows():
    # The decoder is used to validate positive fixtures, not to reformat
    # tokens. Measure exact byte offsets while assembling the expected input.
    def value(token, depth=64):
        json.loads(token, parse_int=str, parse_float=str)
        start = len(token) - len(token.lstrip(" \t\n\r"))
        end = len(token.rstrip(" \t\n\r").encode())
        return ("v", depth, token, f"value {start}:{end}")

    def obj(pairs, depth=64):
        text, spans = "\t { ", {}
        for i, (name, raw) in enumerate(pairs):
            if i:
                text += " ,\n"
            text += name + " \t: "
            start = len(text.encode())
            text += raw
            spans[json.loads(name)] = f"{start}:{len(text.encode())}"
        text += " }\r\n"
        json.loads(text, parse_int=str, parse_float=str)
        return ("o", depth, text, "object " + " ".join(spans.get(k, "-1:-1") for k in FIELDS))

    def bad(token, code, offset, depth=64, mode="v"):
        return (mode, depth, token, f"err {code} {offset}")

    for t in ('"hi"', '""', "true", "false", "null", "-0", "0e-0",
              "-1.23456E+9", "1234567890" * 1024 + "e99999",
              r'"\ud83d\ude03"', '"🍀\\u0000"', r'"\"\\\/\b\f\n\r\t"',
              '"A' + "🍀" * 65537 + '"'):
        yield value("\r\n\t " + t + " \r", 0)
    for t in ("[]", "{}", "[ \n null , -0.1, {}, [] ]",
              '{"x":true,"x":false}', '{"z":[{},[[],{},1]]}'):
        yield value(t)
    yield obj([])
    yield obj([('"x"', '1.23E-004'), ('"z"', '{ "x" : "not selected" }'),
               ('""', '[]'), ('"🍀"', 'null'), (r'"a\nb"', r'"\u001f"'),
               (r'"\u0078"', r'"last"'), (r'"\ud83c\udf40"', '-0')])
    yield obj([('"x"', '[   0 , null, "ok" ]'), ('"p"', '1' + '0'*131072)])
    for depth in (1, 4, 64, 128):
        yield value("[" * depth + "0" + "]" * depth, depth)
        yield value('{"a":' * depth + "0" + "}" * depth, depth)
        yield obj([('"x"', "[" * (depth - 1) + "0" + "]" * (depth - 1))], depth)
        yield bad("[" * (depth + 1) + "]" * (depth + 1), "depth", depth, depth)
        yield bad('{"a":' * (depth + 1) + "0" + "}" * (depth + 1),
                  "depth", 5 * depth, depth)
    yield bad("[" * 100000 + "]" * 100000, "depth", 128, 128)
    for d in (-1, 129, 9223372036854775807):
        for mode in ("v", "o"):
            yield bad("{}", "depth-limit", 0, d, mode)
    yield bad(" {}", "depth", 1, 0)
    for t in ("", "   ", "null", " \t[1]", '  "x"'):
        yield bad(t, "object", len(t) - len(t.lstrip()), 64, "o")
    for t, code, pos in [
        ("", "value", 0), (" \t ", "value", 3), ("\ufeff{}", "value", 0),
        ("\vnull", "value", 0), ("\u00a0[]", "value", 0), ("{} \f", "trailing", 3),
        ("true false", "trailing", 5), ("true\x00", "trailing", 4),
        ("truex", "trailing", 4), ("tru", "literal", 3),
        ("nulX", "literal", 3), ("fale", "literal", 3),
        ("+", "value", 0), ("-.", "number", 1), ("--0", "number", 1),
        ("NaN", "value", 0), ("Infinity", "value", 0), ("-Infinity", "number", 1),
        ("01", "leading-zero", 1), ("-01", "leading-zero", 2),
        ("0.", "fraction", 2), ("1.e", "fraction", 2), ("-1e", "exponent", 3),
        ("0E+", "exponent", 3), ("1e- ", "exponent", 3), ("0x1", "trailing", 1),
        ("[", "value", 1), ("[]]", "trailing", 2), ("[1,]", "value", 3),
        ("[1 2]", "separator", 3), ("[1", "separator", 2),
        ("{", "key", 1), ("{1:2}", "key", 1), ('{"x"', "colon", 4),
        ('{"x":}', "value", 5), ('{"x":0,}', "key", 7),
        ('{"x":0 "y":0}', "separator", 7), ('{"é":}', "value", 6),
        ('{"🍀": [1 2]}', "separator", 12),
        (r'{"\uDC00":0}', "surrogate", 2), (r'{"bad\z":0}', "escape", 6),
        (r'{"x":0,"ignored":[{"a":"\uD800"}]}', "surrogate", 24),
        ('"a\x00"', "control", 2), ('"a\\', "escape", 3), ('"a', "closing-quote", 2),
        (r'["\u12xy"]', "hex", 6), ('"é" .', "trailing", 5),
    ]:
        yield bad(t, code, pos)
        if t.startswith("{"):
            yield bad(t, code, pos, 64, "o")

    rng = random.Random(0xD200)
    keys = ['"x"', r'"\u0078"', '"z"', '""', '"🍀"', r'"\ud83c\udf40"', r'"a\nb"', '"skip"']
    atoms = ["true", "false", "null", "-0", "123e-78", "0.02E+2", r'"a\"\\b"', '"你好🍀"']

    def tree(budget):
        if not budget or rng.random() < 0.55:
            return rng.choice(atoms)
        if rng.choice([True, False]):
            return "[ " + " , ".join(tree(budget - 1) for _ in range(rng.randrange(5))) + " ]"
        return "{ " + ", ".join(rng.choice(keys) + ": " + tree(budget - 1)
                                  for _ in range(rng.randrange(5))) + " }"

    for _ in range(512):
        yield value(tree(6))
        yield obj([(rng.choice(keys), tree(5)) for _ in range(rng.randrange(9))])
        # A malformed final field may not be ignored even after a match.
        prefix = '{"x":' + tree(4) + ',"ignored":['
        yield bad(prefix + "01]}", "leading-zero", len(prefix.encode()) + 1, 64, "o")
        prefix = '{"x":' + tree(4) + ',"ignored":'
        yield bad(prefix + r'"\uDC00"}', "surrogate", len(prefix.encode()) + 1, 64, "o")


def run(work, *cmd, rc=0):
    env = dict(os.environ, YAVO_ALLOC_CHECK="1", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    p = subprocess.run(cmd, cwd=work, env=env, capture_output=True, timeout=240)
    if p.returncode != rc or p.stderr:
        raise AssertionError((cmd, p.returncode, p.stderr[:1200], p.stdout[:1000]))
    return p.stdout


def check(work, yavo, local, cc):
    module = "json" if local else "std/json"
    entry = work / "probe.yv"
    entry.write_bytes((HERE / entry.name).read_bytes().replace(b"use std/json", b"use " + module.encode()))
    if local:
        shutil.copyfile(ROOT / "std/json.yv", work / "json.yv")
    else:
        (work / "json.yv").write_bytes(b"invalid local substitution\n")
        (work / "std").mkdir()
        (work / "std/json.yv").write_bytes(b"invalid local substitution\n")
    report = json.loads(run(work, yavo, "check", entry, "--json"))
    assert not report["diagnostics"] and len(report["sources"]) == (2 if local else 1), report
    rejects = [('let v = json.parseValue("x")', "E0012"),
               ('let v = json.parseValue("x", false)', "E0001"),
               ('let v: JsonSpan = json.parseValue("x", 2)', "E0001"),
               ('let v = json.selectObject("{}", [1], 3)', "E0001")]
    for body, expected in rejects:
        path = work / "reject.yv"
        path.write_text(f"use {module}\nfn main() {{\n{body}\n}}\n", encoding="utf-8")
        report = json.loads(run(work, yavo, "check", path, "--json", rc=1))
        errors = [(Path(d["file"]).name, d["code"]) for d in report["diagnostics"]
                  if d["severity"] == "ERROR"]
        assert errors == [(path.name, expected)], (body, report)
    print(f"{len(rejects)} compile rejects passed", flush=True)
    data = list(rows())
    wire = work / "framed.txt"
    with wire.open("wb") as f:
        for mode, depth, token, _ in data:
            b = token.encode()
            f.write(f"{len(b)} {depth} {mode}\n".encode() + b)

    def test(binary):
        actual = run(work, binary, wire).decode("ascii").splitlines()
        assert len(actual) == len(data), (len(actual), len(data))
        for i, (mode, depth, token, expected) in enumerate(data):
            assert actual[i] == expected, (i, mode, depth, token[:80], expected, actual[i])
        good = sum(not s.startswith("err ") for s in actual)
        print(f"{binary.name}: {good} valid, {len(data)-good} rejected (code and byte offset)", flush=True)

    for mode, flags in (("debug", ()), ("release", ("--release",))):
        binary = work / (mode + (".exe" if os.name == "nt" else ""))
        run(work, yavo, "build", entry, "-o", binary, *flags)
        test(binary)
    if cc:
        c, binary = work / "probe.c", work / "asan-ubsan"
        run(work, yavo, "emit-c", entry, "-o", c)
        run(work, cc, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-DYV_ALLOC_CHECK",
            "-I", ROOT / "compiler/runtime", c, "-o", binary)
        symbols = run(work, "nm", "-u", binary)
        assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
        test(binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--local-module", action="store_true", help="bootstrap with ordinary local imports")
    parser.add_argument("--sanitize-cc", help="Linux generated-C ASan/UBSan compiler")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv-d2-json-") as temp:
        check(Path(temp).resolve(), args.compiler.resolve(), args.local_module, args.sanitize_cc)

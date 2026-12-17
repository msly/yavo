"""Check a compiler against D6 source, diagnostics, generated code and D6 behavioral oracles."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CLI = ("yv-search", "process-batch")
TARGETS = CLI + ("loopback-json", "selfhost")
D6 = "ca5c1c624aaacfa33a736adcc839175d5d4a44eab1db855a42b65fb3e764153f"
GOLDEN = HERE / "frozen.json"


def entry(app):
    return "selfhost/main.yv" if app == "selfhost" else f"examples/{app}/main.yv"


def digest(data):
    return sha256(data).hexdigest()


def source_hashes(root):
    return {str(p.relative_to(root)): digest(p.read_bytes())
            for name in ("selfhost", "std", *("examples/" + a for a in TARGETS[:-1]))
            for p in sorted((root / name).glob("*.yv"))}


def run(root, cmd, expected=0):
    p = subprocess.run(cmd, cwd=root, input=b"", capture_output=True, timeout=90)
    if p.returncode != expected:
        raise RuntimeError((cmd, p.returncode, p.stdout[:500], p.stderr[:500]))
    return p.stdout, p.stderr


def check(c, root, path, negative=False):
    data = {}
    for mode in ([], ["--json"]):
        out, err = run(root, [c, "check", path, *mode], int(negative))
        data["json" if mode else "human"] = [digest(out), digest(err)]
    obj = json.loads(out)
    if obj["error_count"] != int(negative):
        raise ValueError((path, obj))
    if negative:
        d = obj["diagnostics"][0]
        data.update(code=d["code"], start=d["primary"]["start"],
                    line=d["line"], column=d["column"], file=d["file"])
    else:
        data.update(files=len(obj["sources"]), bytes=sum(x["bytes"] for x in obj["sources"]))
    return data


def mutate(c, d6, tmp):
    # Error sources keep relative names; repeat after restoration in the same directory.
    for name in CLI:
        shutil.copytree(d6 / "examples" / name, tmp / name)
    cases = [
        ("yv-search", "main.yv", "args.isHelp(argv)", "args.isHelp(17)"),
        ("yv-search", "workers.yv", "matcher.scan(job.path,", "matcher.scan(1,"),
        ("yv-search", "matcher.yv", "line.contains(needle)", "line.contains(19)"),
        ("process-batch", "main.yv", "args.writeHelp(help)", "args.writeHelp(17)"),
        ("process-batch", "main.yv", "args.isHelp(argv)", "args.isHelp("),
        ("process-batch", "main.yv", "args.isHelp(argv)", "args.unknownHelp(argv)"),
    ]
    found = []
    for name, file, old, new in cases:
        src = tmp / name / file
        original = src.read_text()
        if original.count(old) != 1:
            raise RuntimeError(old)
        src.write_text(original.replace(old, new))
        result = check(c, tmp, f"{name}/main.yv", True)
        if result["file"] != str(src.relative_to(tmp)):
            raise ValueError(result)
        found.append(result)
        src.write_text(original)
        check(c, tmp, f"{name}/main.yv")
    return found


def inspect(compiler, old, source, freeze=False):
    os.environ["YAVO_NO_CACHE"] = "1"
    if freeze and digest(compiler.read_bytes()) != D6:
        raise ValueError("Only the D6 reference can freeze this oracle.")
    expected = {} if freeze else json.loads(GOLDEN.read_text())
    result = dict(files=source_hashes(source), anchor={app: digest((old / entry(app)).read_bytes())
                                                       for app in CLI}, targets={})
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for app in TARGETS:
            path = entry(app)
            data = check(compiler, source, path)
            out = tmp / (app + ".c")
            run(source, [compiler, "emit-c", path, "-o", out])
            data.update(emit_c_sha256=digest(out.read_bytes()), emit_c_bytes=out.stat().st_size)
            result["targets"][app] = data
            if app == "selfhost":
                # The large sample is an input, not a new compiler build.
                continue
            if not freeze and data != expected["targets"][app]:
                raise SystemExit(f"{app}: unexpected C or diagnostics: {data}")
            exe = tmp / app
            run(source, ["cc", "-std=gnu11", "-O1", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK",
                         "-Icompiler/runtime", out, "-o", exe, "-pthread", "-lm"])
            message, err = run(source, [sys.executable, "-B", f"examples/{app}/check.py", exe])
            if err:
                raise RuntimeError(err[:400])
            result.setdefault("existing_tests", {})[app] = message.decode().strip()
        contract = source / "experiments/yv-d6-args/application/contract.py"
        data, err = run(source, [sys.executable, "-B", contract, source, tmp])
        result["behavior"] = json.loads(data)
        result["negative"] = mutate(compiler, source, tmp / "negative")
    if freeze:
        with GOLDEN.open("x") as f:
            print(json.dumps(result, indent=2, sort_keys=True), file=f)
    elif result != expected:
        raise SystemExit("mismatch: " + ", ".join(k for k in result if result[k] != expected[k]))
    print(json.dumps({k: result[k] for k in ("existing_tests", "negative", "targets")}, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "d5", "d6"):
        p.add_argument(name, type=Path)
    p.add_argument("--freeze", action="store_true", help="reference only; never overwrites a fixture")
    args = p.parse_args()
    inspect(*(v.resolve(strict=True) for v in (args.compiler, args.d5, args.d6)), args.freeze)

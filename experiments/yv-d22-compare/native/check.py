"""D21/D22 Linux native gate; invoke with OLD NEW --scratch DIR and staged Zig.

Only valid.yv executes. The four archived repros and a generic instantiation
pass through the real Yavo build driver but never launch a server or client.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
REPRO = HERE.parent / "repro"
MESSAGE = "Box[Interface] does not implement Eq or Ord"
EXPECTED = b"false\ntrue\ntrue\ntrue\nfalse\ntrue\ntrue\ntrue\n"
CASES = [
    (REPRO / "compare-eq.yv", b"=="),
    (REPRO / "compare-ne.yv", b"!="),
    (REPRO / "minimal-eq.yv", b"=="),
    (REPRO / "minimal-ne.yv", b"!="),
    (HERE / "generic-field.yv", b"=="),
    (HERE / "valid.yv", None),
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, error):
    if not ok:
        raise AssertionError(error)


def span(data, op, name):
    require(data.count(op) == 1, (name, op))
    start = data.index(op)
    prefix = data[:start].decode()
    line = prefix.count("\n") + 1
    column = len(prefix.rsplit("\n", 1)[-1]) + 1
    return dict(file=name, start=start, end=start + len(op), line=line, column=column,
                end_line=line, end_column=column + len(op))


def exercise(yavo, stage, fixture, op, work):
    name = fixture.name
    data = fixture.read_bytes()
    negative = op is not None
    reject = negative and stage == "new"
    expected_rc = int(reject)
    folder = work / (stage + "-" + fixture.stem)
    folder.mkdir()
    (folder / name).write_bytes(data)
    result = dict(source_sha256=sha(data), commands=[])
    env = dict(os.environ, TMPDIR=str(folder), YAVO_NO_CACHE="1")

    def call(command, rc):
        proc = subprocess.run(command, cwd=folder, capture_output=True, env=env,
                              timeout=90, stdin=subprocess.DEVNULL)
        record = dict(argv=[Path(command[0]).name, *command[1:]], exit=proc.returncode,
                      stdout_sha256=sha(proc.stdout), stderr_sha256=sha(proc.stderr))
        result["commands"].append(record)
        require(proc.returncode == rc, (stage, name, record, proc.stdout[:1500], proc.stderr[:1500]))
        return proc

    js = call([yavo, "check", name, "--json"], expected_rc)
    doc = json.loads(js.stdout)
    require(not js.stderr and doc["schema"] == "yavo-diagnostics/p0"
            and doc["source_sha256"] == sha(data) and doc["file"] == name
            and doc["error_count"] == len(doc["diagnostics"]) == expected_rc, doc)
    human = b""
    if reject:
        pos = span(data, op, name)
        d = doc["diagnostics"][0]
        require(d["severity"] == "ERROR" and d["code"] == "E0501" and d["message"] == MESSAGE
                and d["primary"] == pos, d)
        result["diagnostic"] = d
        human = f"{name}:{pos['line']}:{pos['column']}: E0501: {MESSAGE}\n".encode()
    for args in [["check", name], ["emit-c", name, "-o", "emit.c"]]:
        p = call([yavo, *args], expected_rc)
        require(not p.stdout and p.stderr == human, (stage, name, p.stdout, p.stderr))

    build = [yavo, "build", name, "--release", "--emit-c", "build.c", "-o", "program"]
    p = call(build, 1 if reject else 4 if negative else 0)
    if reject:
        require(not p.stdout and p.stderr == human, (name, p.stdout, p.stderr))
        b = call([*build, "--json"], 1)
        require(not b.stderr and b.stdout == js.stdout, (name, b.stdout, b.stderr))
        require({item.name for item in folder.iterdir()} == {name}, (name, "unexpected outputs"))
        result["no_outputs"] = True
        return result

    emitted = (folder / "emit.c").read_bytes()
    require(emitted and emitted == (folder / "build.c").read_bytes(), (name, "C mismatch"))
    result["c_sha256"] = sha(emitted)
    exe = folder / "program"
    if negative:
        err = p.stderr.decode(errors="replace")
        require("invalid operands to binary expression" in err and "C toolchain failed" in err
                and op.decode() in err and not exe.exists(), (name, err[:1500]))
        result["backend_error"] = err.replace(str(folder), "<scratch>")[:1500]
    else:
        require(not p.stdout and not p.stderr, (p.stdout, p.stderr))
        result["exe_sha256"] = sha(exe.read_bytes())
        run = call([exe], 0)
        require(run.stdout == EXPECTED and not run.stderr, (run.stdout, run.stderr))
        result["stdout"] = run.stdout.decode()
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--scratch", type=Path, required=True)
    args = ap.parse_args()
    compilers = dict(old=args.old.resolve(strict=True), new=args.new.resolve(strict=True))
    rows = {}
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True), prefix="d22-native-") as tmp:
        for fixture, op in CASES:
            row = {stage: exercise(yavo, stage, fixture, op, Path(tmp))
                   for stage, yavo in compilers.items()}
            if op is None:
                require(row["old"]["c_sha256"] == row["new"]["c_sha256"], "valid program C changed")
            rows[fixture.name] = row
    print(json.dumps(dict(compiler_sha256={k: sha(v.read_bytes()) for k, v in compilers.items()},
                          cases=rows), indent=2))


if __name__ == "__main__":
    main()

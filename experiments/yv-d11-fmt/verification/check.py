#!/usr/bin/env python3
"""Independent, test-only oracle. Formats only temporary copies from a fixed Git tree."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "6d4874b2930446500f7ceebbd8df5a1a877dddb5"
MANIFEST = HERE / "corpus.sha256"
APPS = ("ndjson-to-csv", "yv-search")
SEMANTIC_NEGATIVE = "examples/interface-copy/reject_missing_reader.yv"

# Kept inline: these inputs contain *significant* horizontal whitespace,
# CRLFs and absent final LF that must survive platform checkout settings.
EXTRA = {
    "adjacent": b"""struct Point{x:int}
struct Wrap[T]{value:T}
fn main(){
    let a=Point{x:7}
    let holder=Wrap[Wrap[int]]{value:Wrap[int]{value:11}}
    let Upper= true
    let flags=[true,false]
    if Upper  {
       if flags[0]   {
             println("${a.x}:${holder.value.value}")
       }
    }
}
""",
    "crlf": b'//   head \t  \r\nfn main( ){   \r\n\tprintln("a  b // c")// x  \t\r\n}\r\n',
    "mixed": b'\n \t\r\nfn main()   {\r\n\tlet x=1  \n   println("${x +  2}")\r\n}',
    "no-final": b'fn main(){  println("http://example/")  } // trailing    ',
    "empty": b'',
    "comments": '// 雪\t  // 第二   \n\t\t// " unmatched } \t \n'.encode(),
    "literal": br'''fn main(){
    let a='\''  // \" ' \t
    let b='\\'
    println("\n\r\t\0\"\\\'\u{96ea}\${x}  \t")
}
''',
    "quoted-interpolation": br'''fn main(){
    println("${"a  b // c".len()} ${1 +  2}  {}")
}
''',
    "numbers": b'fn main(){ \nlet _=0x0_a+0b1_0+0o7+1_000\nlet _=1.0e-2\n}\n',
}
BAD = {
    "open-block": b'fn main() {\n  let x = 3\n',
    "bad-list": b'fn main() { let a = [1, 2) }\n',
    "eof-string": b'fn main() { println("a // b) }\n',
    "escape": br'fn main() { println("\q") }',
    "comment": b'fn main() { /* no */ }\n',
    "interpolation": b'fn main() { println("${a") }\n',
    "expression": b'fn main(){ let x = 1 + }\n',
    "byte": b"fn main() { let b = 'ab' }\n",
    "bad-char": b'fn main() { @ }\n',
}

def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, detail):
    if not ok:
        raise RuntimeError(str(detail))


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def baseline():
    """Every direct std/selfhost module and examples/<program>/*.yv, no evidence dirs."""
    files = {}
    for name in git("ls-tree", "-r", "--name-only", BASE, "--", "std", "selfhost", "examples").decode().splitlines():
        if re.fullmatch(r"(?:(?:std|selfhost)|examples/[^/]+)/[^/]+\.yv", name):
            files[name] = git("show", BASE + ":" + name)
    files.update({"positive/" + name + ".yv": data for name, data in EXTRA.items()})
    files.update({"negative/" + name + ".yv": data for name, data in BAD.items()})
    return files


# Independent byte observer, not a parser. Keep the entire literal, including
# its quoted subexpressions, as one opaque span. Longest match for symbols.
ATOM = re.compile(
    rb'(?P<indent>[ \t]+)|(?P<newline>\r\n|\n)|(?P<comment>//[^\n]*?(?=\r?\n|\Z))'
    rb'|(?P<word>[A-Za-z_][A-Za-z_0-9]*)'
    rb'|(?P<number>0[xob][0-9A-Fa-f_]+|[0-9][0-9_]*(?:\.[0-9][0-9_]*)?(?:[eE][+-]?[0-9_]+)?)'
    rb'|(?P<symbol>[-+*][=%]|->|[/%!]=|=[=>]|<[<=]|>[=>]|&&|\|\||\.\.|\?\?|.)'
)


def literal_end(data, start):
    quote = data[start]
    i, braces = start + 1, 0
    while i < len(data):
        ch = data[i]
        if braces:
            if ch in (34, 39):
                i = literal_end(data, i)
                continue
            braces += (ch == 123) - (ch == 125)
        elif ch == 92:
            i += 1
        elif ch == quote:
            return i + 1
        elif quote == 34 and data.startswith(b"${", i):
            braces = 1
            i += 1
        i += 1
    raise ValueError(f"unterminated literal at {start}")


def observe(data):
    # Sequence includes every line break in place, not just their total.
    # A brace adjacent to ] or UpperCase can change AST without changing tokens.
    last, last_end, i = b"", 0, 0
    while i < len(data):
        if data[i] in (34, 39):
            end = literal_end(data, i)
            kind = "byte" if data[i] == 39 else "literal"
        else:
            m = ATOM.match(data, i)
            kind, end = m.lastgroup, m.end()
        if kind != "indent":
            raw = data[i:end]
            if raw == b"{" and (last == b"]" or re.match(rb"[A-Z]", last)):
                yield "adjacent" if last_end == i else "separated", b""
            yield kind, raw
            last, last_end = raw, end
        i = end


def summary(files):
    counts = collections.Counter()
    for name, data in files.items():
        if not name.startswith("negative/"):
            counts.update(k for k, _ in observe(data))
    return {"files": collections.Counter(s.split("/")[0] for s in files),
            "bytes": sum(map(len, files.values())), "observed": counts}


def manifest(files):
    return "".join(f"{sha(data)}  {name}\n" for name, data in sorted(files.items()))


def run(directory, *argv, code=0):
    out = subprocess.run(argv, cwd=directory, capture_output=True, timeout=90)
    require(out.returncode == code, (argv[:4], out.returncode, out.stderr[:400]))
    return out


def snapshot(directory):
    return {f.relative_to(directory).as_posix(): (sha(f.read_bytes()), f.stat().st_mtime_ns,
                                                 f.stat().st_ino, f.stat().st_mode)
            for f in directory.rglob("*") if f.is_file()}


def store(directory, name, data):
    dst = directory / name
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("xb") as f:
        f.write(data)


def files_pass(files, original, formatted, fmt):
    for name, data in files.items():
        store(original, name, data)
    initial = snapshot(original)
    changed, names, results = [], [], {}
    for name, data in files.items():
        if name.startswith("negative/"):
            for flags in ([], ["--check"]):
                p = run(original, fmt, "fmt", *flags, name, code=1)
                require(not p.stdout and b"E0020" in p.stderr and name.encode() in p.stderr,
                        (name, p.stderr[:240]))
            results[name] = "E0020"
            continue
        p = run(original, fmt, "fmt", name)
        require(not p.stderr, (name, p.stderr[:240]))
        rendered = p.stdout
        require(list(observe(data)) == list(observe(rendered)), f"changed atoms: {name}")
        if data != rendered:
            changed.append(name)
        names.append(name)
        store(formatted, name, rendered)
        results[name] = sha(rendered)
    second = snapshot(formatted)
    for name in names:
        p = run(formatted, fmt, "fmt", name)
        require(not p.stderr and sha(p.stdout) == results[name], f"non-idempotent: {name}")
    require("positive/adjacent.yv" in changed, "no layout change on dirty control")
    p = run(original, fmt, "fmt", "--check", *names, code=3)
    require(not p.stderr and p.stdout == "".join(s + "\n" for s in changed).encode(),
            "changed paths differ from --check output")
    p = run(formatted, fmt, "fmt", "--check", *names)
    require(not p.stderr and not p.stdout, "check failed on second pass")
    require(snapshot(original) == initial and snapshot(formatted) == second,
            "formatter changed a file or its metadata")
    return {"accepted": len(names), "rejected": len(files) - len(names),
            "accepted_by_group": collections.Counter(s.split("/")[0] for s in names),
            "changed_by_group": collections.Counter(s.split("/")[0] for s in changed),
            "changed": changed, "outputs": results}


# Compare raw C byte for byte, allowing only movement of the final column of
# line/column pairs on Yavo runtime calls. Even these must point to the exact
# same non-whitespace character in the corresponding before/after source.
def compare_c(name, old, new, original, formatted):
    left, right = old.splitlines(keepends=True), new.splitlines(keepends=True)
    require(len(left) == len(right), f"{name}: generated C line count changed")
    sources = {1: name}
    for path, first in re.findall(rb'^    \{"([^"]+\.yv)", ([0-9]+)\},$', old, re.M):
        sources[int(first)] = path.decode()
    moves, tables = 0, {}
    for a, b in zip(left, right):
        if a == b:
            continue
        # Runtime argument or yv_out aggregate only. Never ignore changed
        # line numbers, file names, operands, literal bytes, or call names.
        fields = rb'(.+?[(,] *)([0-9]+), ([0-9]+)([)}].*)'
        x, y = re.fullmatch(fields, a, re.S), re.fullmatch(fields, b, re.S)
        require(x and y and x.group(1, 2, 4) == y.group(1, 2, 4)
                and re.search(rb'\byv_\w+\(|^yv_out ', x[1]), (name, a[:260], b[:260]))
        line, col1, col2 = int(x[2]), int(x[3]), int(y[3])
        require(line > 0 and col1 > 0 and col2 > 0, (name, a, b))
        first = max(k for k in sources if k <= line)
        path = sources[first]
        if path not in tables:
            tables[path] = [(tree / path).read_bytes().decode().split("\n")
                            for tree in (original, formatted)]
        l, r = (t[line - first] for t in tables[path])
        require(l[col1-1] == r[col2-1] and l[col1-1] not in " \t"
                and re.sub(r"[ \t]", "", l[:col1]) == re.sub(r"[ \t]", "", r[:col2]),
                (name, path, line, col1, col2, a[:200], b[:200]))
        moves += 1
    return moves


def semantic_pass(files, tmp, original, formatted, compiler):
    # Recheck and re-emit with the *unmodified* D10 frontend, including
    # module imports, rather than trusting the formatter's own parser.
    programs = sorted(n for n in files if not n.startswith("negative/")
                      and n != SEMANTIC_NEGATIVE and re.search(rb"^fn main\(", files[n], re.M))
    report = {}
    for name in programs:
        outs, code = [], []
        for tree in (original, formatted):
            run(tree, compiler, "check", name)
            target = tmp / (tree.name + "-" + name.replace("/", "-") + ".c")
            run(tree, compiler, "emit-c", name, "-o", target)
            code.append(target.read_bytes())
            app = name.split("/")[1]
            if app in APPS or name == "positive/adjacent.yv":
                binary = tmp / (tree.name + "-" + app)
                run(tmp, "cc", "-std=gnu11", "-O1", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK",
                    "-I", tmp, target, "-o", binary, "-pthread", "-lm")
                if app in APPS:
                    p = run(tmp, "python3", "-B", tmp / ("check-" + app + ".py"), binary)
                    outs.append(re.search(rb": (\d+) (?:cases|checks) passed", p.stdout)[1].decode())
                else:
                    p = run(tmp, binary)
                    require(p.stdout == b"7:11\n" and not p.stderr, (name, p.stdout, p.stderr))
                    outs.append(p.stdout.decode().strip())
        moves = compare_c(name, *code, original, formatted)
        report[name] = {"changed_columns": moves, "raw_c_sha256": list(map(sha, code))}
        if outs:
            require(outs[0] == outs[1], name)
            report[name]["before_after"] = outs
    for tree in (original, formatted):
        bad = run(tree, compiler, "check", SEMANTIC_NEGATIVE, code=1)
        require(b"E0001" in bad.stderr and b"Lookalike" in bad.stderr and b"Reader" in bad.stderr,
                "lost negative semantic diagnostic")
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("formatter", type=Path, help="D11 executable")
    ap.add_argument("observer", type=Path, help="independent D10 executable")
    ap.add_argument("--tmpdir", type=Path, default=Path.cwd())
    args = ap.parse_args()
    files = baseline()
    require(MANIFEST.read_text("ascii") == manifest(files), "baseline not identical to frozen corpus")
    fmt, compiler = args.formatter.resolve(), args.observer.resolve()
    require(sha(fmt.read_bytes()) != sha(compiler.read_bytes()), "observer cannot be formatter")
    with tempfile.TemporaryDirectory(prefix="d11-verify-", dir=args.tmpdir.resolve()) as d:
        tmp = Path(d)
        original, formatted = tmp / "src1", tmp / "src2"
        store(tmp, "yavo_rt.h", git("show", BASE + ":compiler/runtime/yavo_rt.h"))
        for app in APPS:
            store(tmp, "check-" + app + ".py", git("show", BASE + ":examples/" + app + "/check.py"))
        report = {"base": BASE, "fmt_sha256": sha(fmt.read_bytes()),
                  "observer_sha256": sha(compiler.read_bytes()), **summary(files)}
        report["format"] = files_pass(files, original, formatted, fmt)
        report["semantic"] = semantic_pass(files, tmp, original, formatted, compiler)
        print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

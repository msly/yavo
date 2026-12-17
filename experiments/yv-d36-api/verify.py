"""Offline D36 developer checks. Pass --compiler PATH for embedded-stdlib smoke tests."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOL = ROOT / "tools/seed/agent_api_index.py"
GUIDE = ROOT / "tools/release/AGENTS.md"
BEGIN = "<!-- BEGIN GENERATED STD API -->"
END = "<!-- END GENERATED STD API -->"


def run(*cmd, work, rc=0):
    p = subprocess.run(cmd, cwd=work, capture_output=True, timeout=35)
    assert p.returncode == rc, (cmd, p.returncode, p.stdout, p.stderr)
    return p


def coverage(block):
    # Independent D31 oracle: read the literal payloads that ship, not the
    # generator's module list or extractor. D31 top-level pub starts at column 0.
    embedded = (ROOT / "selfhost/std_source.yv").read_text(encoding="utf-8")
    payloads = re.findall(r'^    if key == "(std/\w+)" \{ return (.+)\.toString\(\) \}$', embedded, re.M)
    parts = re.split(r"^### (std/\w+)$", block, flags=re.M)
    names = [name for name, _ in payloads]
    assert names and len(names) == len(set(names)) and sorted(names) == parts[1::2]
    assert not re.search(r"\b(?:ownedinput|OwnedInput|\w+Owned|drop\s*\()", block)
    sections = dict(zip(parts[1::2], parts[2::2]))
    totals = Counter(modules=len(names))
    for name, literal in payloads:
        source = json.loads(literal.replace(r"\$", "$"))
        assert source.encode() == (ROOT / (name + ".yv")).read_bytes(), name
        signatures = re.findall(r"^pub ([^{]+?)\s*\{", source, re.M)
        body = sections[name]
        headers = [s.split(" {", 1)[0] for s in body.splitlines() if s.startswith("pub ")]
        assert headers == ["pub " + " ".join(s.split()) for s in signatures], name
        for signature in signatures:
            totals[signature.split()[0]] += 1
            totals["multiline"] += "\n" in signature
            totals["borrowed"] += " of " in signature
            totals["generic"] += bool(re.match(r"fn \w+\[", signature))
        for owner, fields in re.findall(r"^pub struct (\w+)[^{]*\{(.*?)^\}", source, re.M | re.S):
            row = re.search(r"^pub struct " + owner + r"\b[^{]*\{([^}]*)\}", body, re.M)
            expected = re.findall(r"^    (\w+:.*)$", fields, re.M)
            assert row and row[1].strip().removesuffix("…").rstrip(", ") == ", ".join(expected), (name, owner)
            totals["fields"] += len(expected)
            totals["private_excluded"] += len(re.findall(r"^    private \w+:", fields, re.M))
        for enum in re.findall(r"^pub enum .*?$", source, re.M):
            assert enum in body, (name, enum)
    return dict(totals), names


def lexical():
    sys.path.insert(0, str(TOOL.parent))
    from agent_api_index import declarations
    public = declarations((HERE / "lexical.yv").read_text(encoding="utf-8"))
    assert len(public) == 2, public
    text = "".join("".join(public).split())
    for piece in ("private:int", "pubfnget(self)->int", "pubfnborrow[T](values:[]T,count:int)->[]Tofvalues"):
        assert piece in text, public
    for hidden in ("secret", "hidden", "decoy", "println", "return"):
        assert hidden not in text.lower(), public


def mutations(work, text, block):
    # Never update checked-in files, including on a failing test.
    target = work / "copy.md"
    tool = [sys.executable, "-B", TOOL, "--index", target]
    changes = {
        "omitted-module": re.sub(r"^### std/args$.*?(?=^### )", "", block, count=1, flags=re.M | re.S),
        "omitted-function": re.sub(r"^pub fn gcd\(.*\n", "", block, count=1, flags=re.M),
        "stale-result": block.replace("-> ?[]int of items", "-> ?[]byte of items", 1),
        "lost-origin": block.replace(" of text", "", 1),
        "lost-generic": block.replace("recvBatch[T]", "recvBatch", 1),
        "truncated-signature": block.replace("selected: inout Vec[JsonSpan]", "", 1),
        "retired-module": block.replace("### std/input", "### std/ownedinput", 1),
        "retired-alias": block.replace("pub fn listen(", "pub fn listenOwned(", 1),
        "private-leak": block.replace("pub struct Input: Drop {", "pub struct Input: Drop { token: int", 1),
    }
    assert len(set(changes.values())) == len(changes) and block not in changes.values()
    for label, bad in changes.items():
        before = text.replace(block, bad, 1).encode()
        target.write_bytes(before)
        p = run(*tool, "--check", work=work, rc=1)
        assert b"stale" in p.stderr.lower() and target.read_bytes() == before, (label, p)
    for _ in range(2):
        run(*tool, "--write", work=work)
        assert target.read_bytes() == text.encode()
    run(*tool, "--check", work=work)
    for bad in [text.replace(BEGIN, ""), text + "\n" + END + "\n"]:
        target.write_bytes(bad.encode())
        refusal = run(*tool, "--write", work=work, rc=1)
        assert b"marker" in refusal.stderr and target.read_bytes() == bad.encode()
    return list(changes)


def embedded_drift(work, names):
    # Mirror only the two tools and their tiny inputs. No checkout edits.
    files = ["tools/seed/embed_std.py", "tools/seed/agent_api_index.py",
             "tools/release/AGENTS.md", "selfhost/std_source.yv"] + [n + ".yv" for n in names]
    for name in files:
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / name).read_bytes())
    cmd = [sys.executable, "-B", work / files[1]]
    run(*cmd, work=work)
    math = work / "std/math.yv"
    before = math.read_bytes()
    assert before.count(b"pub fn gcd(") == 1
    math.write_bytes(before.replace(b"pub fn gcd(", b"pub fn gcD("))
    for message in (b"stale embedded std", b"stale API index"):
        snapshot = {f: (work / f).read_bytes() for f in files}
        result = run(*cmd, "--check", work=work, rc=1)
        assert message in result.stderr and all((work / f).read_bytes() == b for f, b in snapshot.items())
        if message == b"stale embedded std":
            run(sys.executable, "-B", work / files[0], work=work)
    run(*cmd, "--write", work=work)
    run(*cmd, "--check", work=work)
    assert (work / files[2]).read_bytes() == GUIDE.read_bytes().replace(b"pub fn gcd(", b"pub fn gcD(")


def native(work, compiler, cc, intro, names):
    path = work / "main.yv"
    def check(src, code=0):
        path.write_bytes(src.encode())
        p = run(compiler, "check", path, "--json", work=work, rc=code)
        report = json.loads(p.stdout)
        assert report["error_count"] == code, report
        return report["diagnostics"]

    check("use std/{" + ", ".join(n[4:] for n in names) + "}\nfn main() {}\n")
    check((HERE / "lexical.yv").read_text(encoding="utf-8"))
    rejects = [
        ("use std/input\nfn main() { let x = input.stdin()\nprintln(x.token) }", "E0010", "Input.token"),
        ("use std/http\nfn bad(x: HttpConnection) { println(x.token) }\nfn main() {}", "E0010", "HttpConnection.token"),
        ("use std/ownedinput\nfn main() {}", "U0001", "std/ownedinput"),
        ("use std/http\nfn main() { let _ = http.listenOwned() }", "E0010", "listenOwned"),
    ]
    for src, code, message in rejects:
        [error] = check(src, 1)
        assert error["code"] == code and message in error["message"], error

    [form] = re.findall(r"^```yv\n(use std/\{strings, url\}.*?\n)^```$", intro, re.M | re.S)
    mixed = (HERE / "mixed.yv").read_text(encoding="utf-8")
    outputs = {}
    for name, src, expected in [("guide", form, b"a%2Bb+c\n"), ("mixed", mixed, b"7 2 2 0 1\n")]:
        check(src)
        run(compiler, "emit-c", path, "-o", name + ".c", work=work)
        run(cc, "-std=c17", "-O0", "-DYV_ALLOC_CHECK", "-fno-strict-aliasing",
            "-I", ROOT / "compiler/runtime", name + ".c", "-pthread", "-lm", "-o", name, work=work)
        p = run(work / name, work=work)
        assert (p.stdout, p.stderr) == (expected, b""), p
        outputs[name] = p.stdout.decode()
    return dict(compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest(),
                imported=len(names), rejects=[f"{c}: {m}" for _, c, m in rejects], stdout=outputs)


def main():
    if not __debug__:
        raise SystemExit("do not disable assertions")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compiler", type=Path)
    p.add_argument("--cc", default="cc")
    p.add_argument("--scratch", type=Path)
    args = p.parse_args()
    sys.dont_write_bytecode = True
    text = GUIDE.read_bytes().decode()
    intro, tail = text.split(BEGIN)
    block, _ = tail.split(END)
    with tempfile.TemporaryDirectory(prefix="d36-", dir=args.scratch) as tmp:
        work = Path(tmp).resolve()
        run(sys.executable, "-B", TOOL, "--check", work=work)
        stats, names = coverage(block)
        lexical()
        embedded_drift(work / "mirror", names)
        result = dict(coverage=stats, lexical=True, rejected=mutations(work, text, block),
                      idempotent=True, marker_refusals=2, stale_embed_then_index=True)
        if args.compiler:
            result["native"] = native(work, args.compiler.resolve(strict=True), args.cc, intro, names)
        assert GUIDE.read_bytes() == text.encode()
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

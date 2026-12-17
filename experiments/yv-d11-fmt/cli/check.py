"""POSIX black-box acceptance for native yavo fmt; no compiler build or project inputs."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


# Byte-level goldens, including comment-internal and literal-internal whitespace.
RAW = r'''println("汉🙂  // \${literal} \" \\ \t \n \0 \u{0041} ${ x+1 } ${'A'}")'''
NESTED = r'''println("inner=${"a  : // }"}")'''
COMMENT = '// { " /*  两个空格\t${x}  '
DIRTY = 'fn main(){\n\tlet x=1+2  \t\nprintln("${x}")\n}   '
CLEAN = 'fn main() {\n    let x = 1 + 2\n    println("${x}")\n}'
SENTINEL = 'use std/{fs, os}\nfn main() {\n    fs.writeText("never", "executed") catch _ { os.exit(8) }\n}\n'
GOLDENS = {
    "never run.yv": (SENTINEL, SENTINEL),
    "nested.yv": ('fn main(){\nif 1+2==3{// note  \r\nprintln("${42.0:.2}")\n}else{\nprintln(0)\n}\n}',
                  'fn main() {\n    if 1 + 2 == 3 { // note  \r\n        println("${42.0:.2}")\n'
                  '    } else {\n        println(0)\n    }\n}'),
    "无末换行 dirty.yv": (DIRTY, CLEAN),
    "crlf.yv": ((DIRTY + '\n').replace('\n', '\r\n'), (CLEAN + '\n').replace('\n', '\r\n')),
    "mixed.yv": ('fn main(){\r\n \t\nprintln(1) \t\r\n}\n', 'fn main() {\r\n\n    println(1)\r\n}\n'),
    "raw.yv": ('fn main(){\n' + COMMENT + "\nlet x=0xA_B\nlet b='\\n'\n" + RAW
               + '   ' + COMMENT + '\n' + NESTED + '\n}\n',
               'fn main() {\n    ' + COMMENT + "\n    let x = 0xA_B\n    let b = '\\n'\n    "
               + RAW + ' ' + COMMENT + '\n    ' + NESTED + '\n}\n'),
    "just comment.yv": ('  ' + COMMENT, COMMENT),
    "empty.yv": ('', ''),
    "blank.yv": ('\t \n   \r\n', '\n\r\n'),
    "syntax only.yv": ('use missing\nfn main(){\nlet x:int="s"\n}\n',
                       'use missing\nfn main() {\n    let x: int = "s"\n}\n'),
    "extensionless": ('fn main() {}\n', 'fn main() {}\n'),
}
# Diagnostics from the D10 frontend, not produced by the formatter under test.
BAD = {
    "missing brace": ('fn main(){\nprintln("hi")\n}\nfn broken(){\n', '5:1: E0020: unclosed block'),
    "expression": ('fn main(){\nlet x=\n}\n', '3:1: E0020: expected an expression'),
    "string": ('fn main(){\nprintln("oops)\n}\n', '2:9: E0020: unterminated string literal'),
    "unterminated": ('fn main(){\nprintln("${x")\n}\n', "2:10: E0020: unterminated interpolation; expected '}'"),
    "interpolation": ('fn main(){\nprintln("${1+}")\n}\n', '2:14: E0020: expected an expression'),
    "deferred": ('fn main() {\n    println("${1+@}")\n    println("\\q")\n}\n',
                 '2:18: E0020: unexpected character'),
    "unicode column": ('fn main() {\r\n  println("中文🚀\\q")\r\n}\r\n', '2:15: E0020: unknown string escape sequence'),
    "trailing block": ('fn main(){\nprintln("ok")\n}\n/* stray */\n',
                       '4:1: E0020: block comments are not part of Yavo; use // on each line'),
    "trailing nul": ('fn main(){\nprintln("ok")\n}\n\0', '4:1: E0020: unexpected character'),
    "unsupported": ('fn main(){\nprintln("ok")\n}\nconst x=2\n', '4:1: U0001: item is outside the selfhost subset (`const`)'),
}


def require(ok, *detail):
    if not ok:
        raise AssertionError(detail)


def digest(path):
    with path.open("rb") as src:
        h = hashlib.sha256()
        for block in iter(lambda: src.read(65536), b""):
            h.update(block)
        return h.hexdigest()


def snapshot(root):
    # Catch rewrites even when the contents compare equal, plus any new files.
    data = {}
    for path in root.rglob("*"):
        st = path.lstat()
        data[str(path.relative_to(root))] = (st.st_ino, st.st_mode, st.st_mtime_ns, st.st_ctime_ns,
                                            digest(path) if not path.is_symlink() and path.is_file() else None)
    return data


def run(binary, root):
    env = dict(os.environ, TMPDIR=str(root), HOME=str(root), PATH="")
    results = []
    skipped = []
    dirty = "无末换行 dirty.yv"

    def put(name, source):
        (root / name).write_bytes(source.encode())

    def invoke(group, args, status, output="", error=None, sink=None):
        before = snapshot(root)
        p = subprocess.run([binary, "fmt", *args], cwd=root, env=env, input=b"not source\n",
                           stdout=sink or subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        require(before == snapshot(root), "fixture tree changed", args)
        require(p.returncode == status, args, "want", status, "got", p.returncode, p.stderr[:400])
        if output is not None:
            require((p.stdout or b"") == output.encode(), args, "stdout", p.stdout, "expected", output.encode())
        if error is not None:
            require(p.stderr == (error + '\n').encode(), args, "stderr", p.stderr, "expected", error)
        elif status == 2:
            require(b"usage: yavo fmt" in p.stderr, args, "usage", p.stderr)
        else:
            require(not p.stderr, args, p.stderr)
        results.append(dict(group=group, argv=args, status=status,
                            stdout_bytes=len(p.stdout or b""), stderr=p.stderr.decode().strip()))
        return p

    # A malformed sibling is never implicitly selected.
    put("ignored.yv", 'fn broken(')
    put("clean.yv", CLEAN)
    for name, (source, golden) in GOLDENS.items():
        put(name, source)
        invoke("golden", [name], 0, golden)
        changed = source != golden
        invoke("check", ["--check", name], 3 if changed else 0, name + "\n" if changed else "")
        canonical = "canonical " + name
        put(canonical, golden)
        invoke("fixed", [canonical], 0, golden)
        invoke("fixed", ["--check", canonical], 0)

    for flag in ("-h", "--help"):
        p = invoke("help", [flag], 0, None)
        require(b"yavo fmt" in p.stdout and b"--check" in p.stdout, flag, p.stdout)
    for args in ([], ["--"], ["--check"], ["--check", "--"], [""], ["-"], ["-w", dirty],
                 ["--unknown"], [dirty, "clean.yv"], ["--help", dirty], [dirty, "--check"],
                 ["--check", "--check", dirty], ["--check", "absent", "-h"],
                 ["--check", dirty, ""], ["--", "x\ry"], ["--check", "--", "x\ny"]):
        invoke("usage", args, 2)

    for name in ("-", "--check", "--help", "--", "-dash.yv", "a b;$*.yv"):
        put(name, DIRTY)
        invoke("literal", ["--", name], 0, CLEAN)
        invoke("literal", ["--check", "--", "clean.yv", name], 3, name + "\n")
    invoke("multi", ["--check", "empty.yv", "./clean.yv", "extensionless"], 0)
    invoke("multi", ["--check", dirty, "clean.yv", "./crlf.yv", dirty], 3,
           dirty + "\n./crlf.yv\n" + dirty + "\n")
    invoke("multi", ["--check", "--", "--help", "--check", "-"], 3, "--help\n--check\n-\n")

    def fail_both(group, name, expected):
        invoke(group, [name], 1, error=expected)
        # Discard already accumulated differences on the first error, don't report later ones.
        invoke(group, ["--check", dirty, name, "ignored.yv"], 1, error=expected)

    for case, (source, diagnostic) in BAD.items():
        name = case + ".yv"
        put(name, source)
        fail_both("frontend", name, name + ":" + diagnostic)

    put("cr.yv", 'fn\r main() {}\n')
    fail_both("unsafe", "cr.yv", "cr.yv: fmt: unsupported whitespace or unaccounted bytes at byte 2")
    put("depth.yv", 'fn main(){\n' + '(' * 256 + '1' + ')' * 256 + '\n}\n')
    fail_both("unsafe", "depth.yv", "depth.yv:2:256: U0001: formatter delimiter depth limit (256) exceeded")
    (root / "invalid.yv").write_bytes(CLEAN.encode() + b"\xff")
    fail_both("input", "invalid.yv", "invalid.yv: fmt: invalid UTF-8")
    fail_both("input", "missing.yv", "missing.yv: fmt: cannot read input (expected a regular, non-link file)")
    fail_both("input", ".", ".: fmt: cannot read input (expected a regular, non-link file)")

    if Path("/dev/full").is_char_device():
        with open("/dev/full", "wb", buffering=0) as full:
            for args in ([dirty], ["--check", dirty]):
                invoke("write", args, 1, error="fmt: cannot write stdout", sink=full)
    else:
        skipped.append("stdout ENOSPC: /dev/full unavailable")
    # Sparse invalid contents must hit the size limit rather than the lexer.
    with (root / "large.yv").open("wb") as f:
        f.truncate(16 * 1024**2 + 1)
    fail_both("input", "large.yv", "large.yv: fmt: input exceeds 16 MiB")
    return dict(binary_sha256=digest(binary), passed=len(results), skipped=skipped,
                groups=dict(Counter(r["group"] for r in results)), results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yavo", type=Path)
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="Yavo fmt 项目 ") as work:
        require(shutil.disk_usage(work).free > 3 * 1024**3 + 32 * 1024**2, "disk guard")
        print(json.dumps(run(opts.yavo.resolve(strict=True), Path(work)), ensure_ascii=False, indent=2))

"""Differential gates for ordinary-instance and file-range lookup."""
import argparse
from pathlib import Path
import subprocess
import tempfile


def cmd(compiler, directory, *args):
    cp = subprocess.run([compiler, *args], cwd=directory, capture_output=True, timeout=120)
    return cp.returncode, cp.stdout, cp.stderr


def many_files(directory, count=48, width=24):
    """Function names deliberately repeat between modules; no benchmark oracle is inferred."""
    for i in range(count):
        code = [f"fn f0() -> int {{ return {i} }}\n"]
        code.extend(f"fn f{n}() -> int {{ return f{n-1}() + 1 }}\n" for n in range(1, width))
        code.append(f"pub fn answer() -> int {{ return f{width-1}() }}\n")
        (directory / f"m{i}.yv").write_text("".join(code))
    (directory / "empty.yv").write_text("pub struct Empty { value: int }\n")
    imports = [f"use m{i}\n" for i in range(count)]
    imports.insert(count // 2, "use empty\n")
    main = ["fn main() {\n    var n = 0\n"]
    main.extend(f"    n += m{i}.answer()\n" for i in reversed(range(count)))
    main.append("    println(n)\n}\n")
    (directory / "main.yv").write_text("".join(imports + main))
    return f"{count*(count-1)//2 + count*(width-1)}\n".encode()


def verify(before, after, d, entry, expected_code, oracle=None):
    for args in (["check", entry], ["check", entry, "--json"]):
        old = cmd(before, d, *args)
        new = cmd(after, d, *args)
        if new != old or old[0] != expected_code:
            raise AssertionError((args, old, new))
    output = d / "export.c"
    code = []
    for compiler in (before, after):
        result = cmd(compiler, d, "emit-c", entry, "-o", str(output))
        if result[0] != expected_code:
            raise AssertionError(result)
        code.append((result, output.read_bytes() if output.exists() else None))
        output.unlink(missing_ok=True)
    if code[0] != code[1] or ((code[0][1] is None) != bool(expected_code)):
        raise AssertionError(f"generated C or failure output changed: {entry}")
    if oracle is not None:
        for compiler in (before, after):
            result = cmd(compiler, d, "run", entry, "--release")
            if result != (0, oracle, b""):
                raise AssertionError((entry, result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    before, after = args.before.resolve(), args.after.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        oracle = many_files(d)
        verify(before, after, d, "main.yv", 0, oracle)
        tests = Path(__file__).resolve().parents[3] / "selfhost" / "tests"
        for file, expected in [
            ("genericmethods74/run_modules.yv", 0),
            ("genericmethods74/run_generic_call_chain.yv", 0),
            ("genericmethods74/run_recursion.yv", 0),
            ("genericmethods74/reject_called_invalid_body.yv", 1),
            ("genericmethods74/reject_private_owner.yv", 1),
            ("dyncaps80/run_dynamic_methods.yv", 0),
            ("channels79/run_generic_channel.yv", 0),
        ]:
            verify(before, after, d, str(tests / file), expected)
        for source in [
            "use m0\nfn main() { println(m0.f0()) }\n",
            "use empty\nuse m0\nfn main() { println(empty.answer()) }\n",
            "use m0\nfn main() { println(answer()) }\n",
            "fn duplicate() {}\nfn duplicate() {}\nfn main() {}\n",
            "struct A { fn v(self) {} \n fn v(self) {} }\nfn main() {}\n",
        ]:
            (d / "bad.yv").write_text(source)
            verify(before, after, d, "bad.yv", 1)
        print("13/13: check, check --json, emit-c differential; repeated names in "
              "48 modules + a module with no functions: Release oracle OK on both compilers")


if __name__ == "__main__":
    main()

"""A1 candidate gate: build/run, JSON rejections, C call shape and effect honesty."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).with_name("callback.yv")
ROOT = Path(__file__).resolve().parents[3]
EXPECTED = b"5\n2\n-1\n2\n1\n2\n-1\n-1\n12\n1\n"
COMMON = """fn inc(x: int) -> int { return x + 1 }
fn useIt(f: fn(int) -> int) -> int { return f(1) }
"""
CASES = {
    "result_mismatch": ("E0001", "fn wrong(x: int) -> bool { return true }\nfn main() { println(useIt(wrong)) }"),
    "argument_mismatch": ("E0001", "fn wrong(x: bool) -> int { return 1 }\nfn main() { println(useIt(wrong)) }"),
    "target_arity": ("E0001", "fn wrong(x: int, y: int) -> int { return x }\nfn main() { println(useIt(wrong)) }"),
    "owning_target": ("E0001", "fn wrong(x: sink int) -> int { return x }\nfn main() { println(useIt(wrong)) }"),
    "inout_target": ("E0001", "fn wrong(x: inout int) -> int { return x }\nfn main() { println(useIt(wrong)) }"),
    "generic_target": ("E0001", "fn plain[T](x: T) -> T { return x }\nfn main() { println(useIt(plain)) }"),
    "unknown_target": ("E0010", "fn main() { println(useIt(missing)) }"),
    "computed_target": ("U0001", "fn main() { println(useIt(inc(4))) }"),
    "literal_lambda": ("U0001", "fn main() { println(useIt((n) => n + 1)) }"),
    "forward": ("U0001", "fn f(g: fn(int) -> int) -> int { return useIt(g) }\nfn main() {}"),
    "local": ("U0001", "fn f(g: fn(int) -> int) { let _ = g }\nfn main() {}"),
    "return": ("U0001", "fn f(g: fn(int) -> int) -> int { return g }\nfn main() {}"),
    "box": ("U0001", "fn f(g: fn(int) -> int) { let _ = Box(g) }\nfn main() {}"),
    "collection": ("U0001", "fn f(g: fn(int) -> int) { let _ = [g] }\nfn main() {}"),
    "replace": ("U0001", "fn f(g: fn(int) -> int) { let _ = replace(&g, 1) }\nfn main() {}"),
    "assignment": ("E0014", "fn f(g: fn(int) -> int) { g = 1 }\nfn main() {}"),
    "address": ("U0001", "fn f(g: fn(int) -> int) { let ptr: &int = &g }\nfn main() {}"),
    "bad_invocation_count": ("E0012", "fn f(g: fn(int) -> int) { println(g()) }\nfn main() {}"),
    "bad_invocation_type": ("E0001", "fn f(g: fn(int) -> int) { println(g(false)) }\nfn main() {}"),
    "generic_receiver": ("U0001", "fn f[T](g: fn(int) -> int, x: T) {}\nfn main() {}"),
    "nested_closure": ("U0001", "fn f(g: fn(int) -> int) { var v = [1, 2]\n v.sortBy((a, b) => g(a) < g(b)) }\nfn main() {}"),
    "spawn_callback_receiver": ("U0001", "fn main() { scope { let _ = spawn useIt(inc) } }"),
    "spawn_inside_callback_receiver": ("U0001", "fn f(g: fn(int) -> int) { scope { let _ = spawn inc(1) } }\nfn main() {}"),
    "field_value": ("U0001", "struct S { n: int }\nfn f(g: fn(int) -> int) { let _ = S{n: g} }\nfn main() {}"),
    "return_borrow_source": ("U0001", "fn f(g: fn(int) -> int) -> str of g { return \"text\" }\nfn main() {}"),
    "type_outside_parameter": ("E0020", "struct Bad { callback: fn(int) -> int }\nfn main() {}"),
}


def check(compiler, sanitize):
    exe = str(compiler.resolve())
    env = dict(os.environ, YAVO_ALLOC_CHECK="1")
    with tempfile.TemporaryDirectory(prefix="yavo-a1-") as temp:
        folder = Path(temp)

        def run(*cli, timeout=30):
            return subprocess.run([exe, *map(str, cli)], capture_output=True,
                                  timeout=timeout, cwd=folder, env=env)

        for mode in ((), ("--release",)):
            print("A1 build/run: " + ("Release" if mode else "Debug"), flush=True)
            # A cold native Zig runtime can take longer than the frontend checks.
            p = run("run", SOURCE, *mode, timeout=300)
            assert (p.returncode, p.stdout, p.stderr) == (0, EXPECTED, b""), p
        for name, (code, source) in CASES.items():
            path = folder / (name + ".yv")
            path.write_text(COMMON + source + "\n", encoding="utf-8")
            p = run("check", path, "--json")
            assert p.returncode == 1 and not p.stderr, (name, p)
            d = json.loads(p.stdout)["diagnostics"]
            assert d[0]["code"] == code, (name, code, d)
        c = folder / "callback.c"
        p = run("emit-c", SOURCE, "-o", c)
        assert p.returncode == 0 and not p.stderr, p
        ctext = c.read_text(encoding="utf-8")
        assert re.search(r"bool \(\*v_\d+\)\(int64_t\)", ctext), "missing typed function pointer"
        assert re.search(r"bool t_\d+ = v_\d+\(t_\d+\);", ctext), "missing indirect typed call"
        assert re.search(r"sh_fn_\d+\(t_\d+, sh_fn_\d+\)", ctext), "missing plain named function argument"
        body = re.search(r"static sh_optional_\d+ sh_fn_\d+\(yv_vec v_\d+, bool \(\*v_\d+\)\(int64_t\)\)\s*\{([\s\S]*?)\n\}", ctext)
        assert body and not re.search(r"yv_\w*(alloc|box)_?\w*\(", body[1]), "callback loop allocated an adapter"
        p = run("allocations", "first", "--file", SOURCE, "--json")
        report = json.loads(p.stdout)
        assert p.returncode == 0 and report["status"] == "unknown" and report["has_unknown"], report
        if sanitize:
            name = folder / "sanitized"
            subprocess.run([sanitize, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer",
                            "-fno-pie", "-no-pie", "-DYV_ALLOC_CHECK", "-fsanitize=address,undefined",
                            "-I", ROOT / "compiler/runtime", c, "-o", name],
                           check=True, timeout=120, cwd=folder)
            p = subprocess.run([name], capture_output=True, timeout=30, cwd=folder,
                               env=dict(env, ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                                        UBSAN_OPTIONS="halt_on_error=1"))
            assert (p.returncode, p.stdout, p.stderr) == (0, EXPECTED, b""), p
    print(f"A1: Debug/Release, {len(CASES)} rejections, typed C call and conservative allocation effect passed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", nargs="?", type=Path)
    parser.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--sanitize-cc", help="run emitted C under GCC ASan and UBSan on Linux")
    args = parser.parse_args()
    if bool(args.compiler) == bool(args.bootstrap_output):
        parser.error("use a compiler path or --bootstrap-output, not both")
    if args.compiler:
        check(args.compiler, args.sanitize_cc)
    else:
        sys.path.insert(0, str(ROOT / "tools/ci"))
        import selfhost_driver
        drivers, _ = selfhost_driver.bootstrap_drivers(args.bootstrap_output, {})
        for name, compiler in drivers:
            print(f"A1 on {name}", flush=True)
            check(compiler, args.sanitize_cc)


if __name__ == "__main__":
    main()

"""A1 + A2 candidate gate: build/run, JSON rejections, C call shape and effect honesty."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[3]
PROGRAMS = {
    "callback.yv": b"5\n2\n-1\n2\n1\n2\n-1\n-1\n12\n1\n",
    "literal.yv": b"1\n7\n2\n2\n12\nfalse\n5\n5\n5\n-1\n-1\n",
    "borrowed.yv": b"5\n9\n5\n9\n59\n5\n5\n5\n3\n",
}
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
    "literal_arity": ("E0012", "fn main() { println(useIt((a, b) => a + b)) }"),
    "literal_arg_type": ("E0001", "fn main() { println(useIt((n: bool) => 1)) }"),
    "literal_result_type": ("E0001", "fn main() { println(useIt((n) => true)) }"),
    "literal_incomplete": ("E0013", "fn main() { println(useIt((n) => { if n > 1 { return 1 } })) }"),
    "literal_stored": ("U0001", "fn main() { let f = (n: int) => n + 1\n println(useIt(f)) }"),
    "literal_nested": ("U0001", "fn main() { println(useIt((n) => useIt((m) => m + 1))) }"),
    "literal_reentry": ("U0001", "fn main() { println(useIt((n) => useIt(inc))) }"),
    "literal_spawn": ("U0001", "fn main() { scope { let _ = spawn useIt((n) => n + 1) } }"),
    "literal_inside_spawn": ("U0001", "fn main() { println(useIt((n) => { scope { let _ = spawn inc(n) }\n return n })) }"),
    "capture_write": ("E0014", "fn main() { var k = 4\n println(useIt((n) => { k += n\n return k })) }"),
    "capture_move": ("E0401", "fn eat(v: sink Vec[int]) -> int { return v.len() }\nfn main() { let v = [1]\n println(useIt((n) => eat(v))) }"),
    "capture_mutate": ("E0014", "fn main() { var v = [1]\n println(useIt((n) => { v.push(n)\n return n })) }"),
    "capture_moved_before": ("E0402", "fn main() { let v = [1]\n let other = v\n println(useIt((n) => n + v[0])) }"),
    "capture_sink_after": ("E0102", "fn test(f: fn(int) -> int, dest: sink Vec[int]) -> int { return f(dest.len()) }\nfn main() { let v = [1]\n println(test((n) => n + v[0], v)) }"),
    "capture_sink_before": ("E0402", "fn test(dest: sink Vec[int], f: fn(int) -> int) -> int { return f(dest.len()) }\nfn main() { let v = [1]\n println(test(v, (n) => n + v[0])) }"),
    "capture_alias_write": ("E0102", "fn test(f: fn(int) -> int, dest: inout Vec[int]) -> int { dest.push(2)\n return f(1) }\nfn main() { var v = [1]\n let slice = v[0..1]\n println(test((n) => n + slice[0], &v)) }"),
    "capture_alias_write_before": ("E0102", "fn test(dest: inout Vec[int], f: fn(int) -> int) -> int { dest.push(2)\n return f(1) }\nfn main() { var v = [1]\n let slice = v[0..1]\n println(test(&v, (n) => n + slice[0])) }"),
    "capture_alias_move": ("E0102", "fn test(f: fn(int) -> int, dest: sink Vec[int]) -> int { return f(dest.len()) }\nfn main() { let v = [1]\n let slice = v[0..1]\n println(test((n) => n + slice[0], v)) }"),
    "capture_later_effect": ("E0102", "fn test(f: fn(int) -> int, count: int) -> int { return f(count) }\nfn grow(v: inout Vec[int]) -> int { v.push(2)\n return v.len() }\nfn main() { var v = [1]\n let slice = v[0..1]\n println(test((n) => n + slice[0], grow(&v))) }"),
    "capture_spawn": ("U0001", "fn main() { let limits = [2]\n scope { let _ = spawn useIt((n) => n + limits[0]) } }"),
    "capture_alias_move_before": ("E0102", "fn test(dest: sink Vec[int], f: fn(int) -> int) -> int { return f(dest.len()) }\nfn main() { let v = [1]\n let slice = v[0..1]\n println(test(v, (n) => n + slice[0])) }"),
    "capture_deep_alias": ("E0102", "fn test(f: fn(int) -> int, dest: inout Vec[int]) -> int { dest.push(2)\n return f(1) }\nfn main() { var v = [1]\n let slice = v[0..1]\n let nested = slice[0..1]\n println(test((n) => n + nested[0], &v)) }"),
    "capture_reentry_in_receiver": ("U0001", "fn other(f: fn(int) -> int) -> int { return useIt(inc) }\nfn main() { println(other((n) => n + 1)) }"),
    "capture_nested_builtin": ("U0001", "fn main() { println(useIt((n) => { var a = [n,1]\n a.sortBy((u,v) => u < v)\n return a[0] })) }"),
    "capture_inout": ("U0001", "fn probe(k: inout int) -> int { return useIt((n) => n + k) }\nfn main() { var k = 3\n println(probe(&k)) }"),
    "capture_inout_argument": ("E0014", "fn touch(x: inout int) -> int { x += 1\n return x }\nfn main() { var n = 1\n println(useIt((i) => touch(&n) + i)) }"),
    "capture_unsupported_type": ("U0001", "fn main() { let s = \"z\".toString()\n println(useIt((n) => s.len() + n)) }"),
    "literal_in_sort": ("U0001", "fn main() { var v = [3, 1, 2]\n v.sortBy((a, b) => a + useIt((n) => n + 1) < b) }"),
    "literal_in_update": ("U0001", "fn main() { var m: Map[int, int] = [:]\n m.update(0, 6, (n) => n + useIt((x) => x + 1)) }"),
    "literal_in_heap": ("U0001", "fn main() { var h = Heap[int].by((a, b) => a + useIt((n) => n + 1) < b)\n h.push(3) }"),
    "capture_nested_update": ("U0001", "fn main() { println(useIt((n) => { var m: Map[int, int] = [:]\n m.update(0, n, (x) => x + 1)\n return n })) }"),
    "capture_nested_heap": ("U0001", "fn main() { println(useIt((n) => { let q = Heap[int].by((u,v) => u < v)\n return q.len() + n })) }"),
}


def probe_allocations(cc, folder, ctext, borrowed):
    # A unique source signature identifies probe(), not an unstable function ID.
    params = r"yv_vec v_\d+, " * (2 if borrowed else 1)
    ids = re.findall(r"static int64_t (sh_fn_\d+)\(" + params + r"bool v_\d+\)\s*\{", ctext)
    assert len(ids) == 1, ids
    binary = folder / "allocation-probe"
    subprocess.run([cc, "-std=c17", "-O0", "-fno-builtin", "-DYV_ALLOC_CHECK",
                    "-DPROBE=" + ids[0], *(["-DA2_BORROWED"] if borrowed else []),
                    "-I", folder, "-I", ROOT / "compiler/runtime",
                    HERE / "allocation_probe.c", "-o", binary,
                    "-Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc"],
                   check=True, timeout=120, cwd=folder)
    subprocess.run([binary], check=True, timeout=30, cwd=folder)


def check(compiler, sanitize):
    for name, expected in PROGRAMS.items():
        check_program(compiler, sanitize, HERE / name, expected)
    print(f"A1 + A2: {len(PROGRAMS)} programs, Debug/Release, {len(CASES)} rejections, typed C and allocation checks passed")


def check_program(compiler, sanitize, source, expected):
    exe = str(compiler.resolve())
    env = dict(os.environ, YAVO_ALLOC_CHECK="1")
    with tempfile.TemporaryDirectory(prefix="yavo-a1-") as temp:
        folder = Path(temp)

        def run(*cli, timeout=30):
            return subprocess.run([exe, *map(str, cli)], capture_output=True,
                                  timeout=timeout, cwd=folder, env=env)

        for mode in ((), ("--release",)):
            print(source.name + " build/run: " + ("Release" if mode else "Debug"), flush=True)
            # A cold native Zig runtime can take longer than the frontend checks.
            p = run("run", source, *mode, timeout=300)
            assert (p.returncode, p.stdout, p.stderr) == (0, expected, b""), p
        for name, (code, invalid) in (CASES.items() if source.name == "callback.yv" else ()):
            path = folder / (name + ".yv")
            imports = "use std/collections\n" if "Heap[int]" in invalid else ""
            path.write_text(imports + COMMON + invalid + "\n", encoding="utf-8")
            p = run("check", path, "--json")
            assert p.returncode == 1 and not p.stderr, (name, p)
            d = json.loads(p.stdout)["diagnostics"]
            assert d[0]["code"] == code, (name, code, d)
        c = folder / "fixture.c"
        p = run("emit-c", source, "-o", c)
        assert p.returncode == 0 and not p.stderr, p
        ctext = c.read_text(encoding="utf-8")
        # The context is an extra pointer, not an untyped function-pointer cast.
        signature = r"bool \(\*v_\d+\)\(void \*, int64_t\), void \*sh_env_\d+"
        assert re.search(signature, ctext), "missing typed function pointer and context"
        assert re.search(r"bool t_\d+ = v_(\d+)\(sh_env_\1, t_\d+\);", ctext), "wrong indirect call"
        body = re.search(r"static sh_optional_\d+ sh_fn_\d+\(yv_vec v_\d+, " + signature +
                         r"\)\s*\{([\s\S]*?)\n\}", ctext)
        assert body and not re.search(r"yv_\w*(alloc|box)_?\w*\(", body[1]), "callback loop allocated an adapter"
        if source.name == "borrowed.yv":
            assert re.search(r"void \*sh_ctx_\d+\[\] = \{[^}]*&", ctext), "missing stack context"
            assert re.search(r"sh_callback_\d+, sh_ctx_\d+", ctext), "missing captured argument"
        else:
            assert re.search(r"sh_callback_\d+, NULL", ctext), "missing context-free argument"
            assert "sh_ctx_" not in ctext, "unneeded capture context"
        p = run("allocations", "first", "--file", source, "--json")
        report = json.loads(p.stdout)
        assert p.returncode == 0 and report["status"] == "unknown" and report["has_unknown"], report
        if source.name != "callback.yv":
            p = run("allocations", "probe", "--file", source, "--json")
            report = json.loads(p.stdout)
            assert p.returncode == 0 and report["status"] == "may_alloc" and report["has_unknown"], report
        if sanitize:
            name = folder / "sanitized"
            subprocess.run([sanitize, "-std=c17", "-O1", "-g", "-fno-omit-frame-pointer",
                            "-fno-pie", "-no-pie", "-DYV_ALLOC_CHECK", "-fsanitize=address,undefined",
                            "-I", ROOT / "compiler/runtime", c, "-o", name],
                           check=True, timeout=120, cwd=folder)
            p = subprocess.run([name], capture_output=True, timeout=30, cwd=folder,
                               env=dict(env, ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                                        UBSAN_OPTIONS="halt_on_error=1"))
            assert (p.returncode, p.stdout, p.stderr) == (0, expected, b""), p
            if source.name != "callback.yv":
                probe_allocations(sanitize, folder, ctext, source.name == "borrowed.yv")


def main():
    if not __debug__:
        raise SystemExit("callback gate requires Python assertions")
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
            print(f"A1 + A2 on {name}", flush=True)
            check(compiler, args.sanitize_cc)


if __name__ == "__main__":
    main()

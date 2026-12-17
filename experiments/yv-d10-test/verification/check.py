"""Independent POSIX black-box checks. Test-only Python, never used by yavo."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import time


SENTINEL = '''use std/{fs, os}
fn main() {
    fs.writeText("never", "executed") catch _ { os.exit(8) }
}
'''
GOOD = 'fn main() { println("ok") }\n'
BAD = 'fn main() {\n    let n: int = "bad"\n    println(n)\n}\n'
DIAG = b':2:5: E0001: expected int, found str'
LOUD = '''fn main() {
    for i in 0..2200 {
        print("甲甲甲甲甲甲甲甲甲甲")
        eprintln("xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx")
    }
}
'''
CAP = 65536


def require(cond, *detail):
    if not cond:
        raise AssertionError(tuple(str(d)[:600] for d in detail))


def snapshot(project):
    # Check both new names and mutations. Never follow fixture links or read FIFOs.
    return {str(p.relative_to(project)):
            os.readlink(p) if p.is_symlink() else
            hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else
            p.lstat().st_mode for p in project.rglob("*")}


class Session:
    def __init__(self, binary, root):
        self.binary = binary
        self.base = root
        self.tmp = root / "private tmp"
        self.tmp.mkdir()
        self.env = dict(os.environ, TMPDIR=str(self.tmp), YAVO_NO_CACHE="1")
        for key in ["ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR"]:
            self.env.setdefault(key, str(root / key))
        self.invocations = self.cases = 0

    def project(self, name, files):
        self.cwd = self.base / ("项目 " + name)
        self.cwd.mkdir()
        for path, text in files.items():
            p = self.cwd / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        return self.cwd

    def invoke(self, args, code):
        require(shutil.disk_usage(self.tmp).free >= 3 * 1024**3, "disk guard")
        before = snapshot(self.cwd)
        start = time.monotonic_ns()
        p = subprocess.run([self.binary, "test", *args], cwd=self.cwd, env=self.env,
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=180)
        self.wall_ms = (time.monotonic_ns() - start) / 1e6
        self.invocations += 1
        require(p.returncode == code, self.cwd.name, args, "exit", p.returncode,
                "expected", code, p.stdout[:600], p.stderr[:600])
        require(before == snapshot(self.cwd), args, "project changed")
        require(not any(self.tmp.iterdir()), args, "temp leak", list(self.tmp.iterdir()))
        return p

    def machine(self, args, code):
        p = self.invoke(["--json", *args], code)
        require(not p.stderr and p.stdout.endswith(b"\n"), args, p.stderr, p.stdout[:200])
        rows = [json.loads(line.decode("utf-8")) for line in p.stdout[:-1].split(b"\n")]
        require(all(r["schema"] == "yavo-test/v1" for r in rows), "schema", args)
        return rows

    def reject(self, *args):
        rows = self.machine(args, 2)
        require(len(rows) == 1 and rows[0]["event"] == "error" and rows[0]["message"],
                "expected one selection error", args, rows)

    def suite(self, args, expected):
        passed = sum(status == "pass" for _, status in expected)
        rows = self.machine(args, int(passed != len(expected)))
        summary = rows.pop()
        require(summary == dict(schema="yavo-test/v1", event="summary", total=len(expected),
                                passed=passed, failed=len(expected) - passed), summary)
        require([(r["path"], r["status"]) for r in rows] == expected, expected, rows)
        for r in rows:
            require(r["event"] == "case" and type(r["duration_ms"]) is int and
                    r["duration_ms"] >= 0 and type(r["code"]) is int and
                    type(r["signal"]) is int, r)
            require(r["stage"] == ("compile" if r["status"] == "compile_fail" else "run"), r)
            if r["status"] == "pass":
                require((r["code"], r["signal"]) == (0, 0), r)
            for name in ["stdout", "stderr"]:
                require(r[name + "_encoding"] == ("hex" if name == "stdout" and
                        r["status"] == "output_limit" else "utf8"), name, r)
            for key in ["out_truncated", "err_truncated"]:
                require(r[key] is (r["status"] == "output_limit"), key, r)
        self.cases += len(rows)
        return rows


def selection(s):
    s.project("empty", {"ignored.yv": SENTINEL, "child/nested_test.yv": SENTINEL})
    s.reject()
    p = s.invoke([], 2)
    require(b"*_test.yv" in p.stderr, "empty", p)
    root = s.project("arguments", {"a_test.yv": SENTINEL, "notes.txt": SENTINEL})
    for flag in ("-h", "--help"):
        p = s.invoke([flag], 0)
        require(b"yavo test" in p.stdout and b"*_test.yv" in p.stdout, p)
    for args in (["--bad"], ["--help", "a_test.yv"], ["--"], ["-dash.yv"],
                 ["--timeout-ms"], ["--timeout-ms", "1", "--timeout-ms", "2"],
                 ["a_test.yv", "--timeout-ms", "1"], ["a_test.yv", "--json"]):
        p = s.invoke(args, 2)
        require(p.stdout or p.stderr, "no diagnostic", args)
    s.reject("--json")
    for v in ["", "0", "-1", "+1", "1s", " 1", "3600001", "9" * 50]:
        s.reject("--timeout-ms", v)
    outside = s.base / "outside.yv"
    outside.write_text(SENTINEL, encoding="utf-8")
    (root / "link.yv").symlink_to(outside)
    (root / "door").symlink_to(s.base, target_is_directory=True)
    for name in ["a_test.yv", "./a_test.yv", "", ".yv", "notes.txt", "missing.yv",
                 "../outside.yv", "./../outside.yv", "..\\outside.yv", str(outside),
                 "door/outside.yv", "link.yv", "C:outside.yv"]:
        s.reject("a_test.yv", name)
    # All selection errors must precede execution of the first valid file.
    for name, kind in [("z_test.yv", "link"), ("zz_test.yv", "directory"),
                       ("zzz_test.yv", "fifo")]:
        entry = root / name
        if kind == "link":
            entry.symlink_to(outside)
        elif kind == "directory":
            entry.mkdir()
        else:
            os.mkfifo(entry)
        s.reject()
        if kind == "directory":
            entry.rmdir()
        else:
            entry.unlink()


def imports(s):
    # Even an otherwise-valid imported module must not cross a symlink.
    helper = "pub fn answer() -> int { return 42 }\n"
    chain = "use helper\npub fn answer() -> int { return helper.answer() }\n"
    root = s.project("imports", {"helper.yv": helper, "adapter.yv": chain,
        "entry.yv": "use adapter\nfn main() { println(adapter.answer()) }\n",
        "nested.yv": "use sub/helper\nfn main() { println(helper.answer()) }\n"})
    (r,) = s.suite(["entry.yv"], [("entry.yv", "pass")])
    require(r["stdout"] == "42\n", r)
    sibling = s.base / "sibling"
    sibling.mkdir()
    (root / "helper.yv").rename(sibling / "helper.yv")
    (root / "helper.yv").symlink_to(sibling / "helper.yv")
    (root / "sub").symlink_to(sibling, target_is_directory=True)
    rows = s.suite(["nested.yv", "entry.yv"],
                   [("entry.yv", "compile_fail"), ("nested.yv", "compile_fail")])
    for r, code in zip(rows, ["E0010", "U0001"]):
        require(r["code"] != 0 and code in (r["stderr"] + r["stdout"]) and
                "42\n" not in r["stdout"], "import policy", r)


def execution(s):
    # Literal shell metacharacters and names without _test in explicit mode.
    name = "b 空 格;$.yv"
    s.project("explicit", {name: GOOD, "-dash.yv": GOOD, "ignored_test.yv": SENTINEL})
    rows = s.suite(["--timeout-ms", "3600000", "--", "./" + name, "-dash.yv"],
                   [("-dash.yv", "pass"), (name, "pass")])
    require(all(r["stdout"] == "ok\n" for r in rows), rows)
    s.project("mixed", {"雪_test.yv": GOOD, "c_test.yv": "fn main() { while true {} }\n",
        "a_test.yv": BAD, "d_test.yv": LOUD, "ignored.yv": SENTINEL,
        "b_test.yv": 'use std/os\nfn main() {\n    eprintln("oops")\n    os.exit(7)\n}\n'})
    bad, fail, hang, loud, last = s.suite(["--timeout-ms", "600"], [
        ("a_test.yv", "compile_fail"), ("b_test.yv", "run_fail"), ("c_test.yv", "timeout"),
        ("d_test.yv", "output_limit"), ("雪_test.yv", "pass")])
    require(bad["code"] != 0 and b"a_test.yv" + DIAG in
            (bad["stderr"] + bad["stdout"]).encode(), bad)
    require(fail["code"] == 7 and fail["stderr"] == "oops\n", fail)
    require(hang["duration_ms"] >= 600, hang)
    require(loud["code"] == 0 and bytes.fromhex(loud["stdout"]) == ("甲" * 22000).encode()[:CAP]
            and loud["stderr"] == ("x" * 32 + "\n") * (CAP // 33) + "x" * (CAP % 33), loud)
    require(last["stdout"] == "ok\n", "case after timeout", last)
    p = s.invoke(["雪_test.yv", "a_test.yv"], 1)
    require(b'FAIL "a_test.yv"' in p.stdout and DIAG in p.stdout and
            'PASS "雪_test.yv"'.encode() in p.stdout and
            p.stdout.endswith(b"tests: 2, 1 passed, 1 failed\n"), p)
    s.cases += 2


def timing(s, n):
    s.project("timing", {"ok_test.yv": GOOD})
    wall, case = [], []
    for index in range(n + 1):
        (r,) = s.suite([], [("ok_test.yv", "pass")])
        require(r["stdout"] == "ok\n", r)
        if index:  # separate warm-up, retain all measured runs
            wall.append(s.wall_ms)
            case.append(r["duration_ms"])
    print(json.dumps(dict(wall_ms=wall, case_ms=case, median_wall_ms=statistics.median(wall),
                          median_case_ms=statistics.median(case))))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("compiler", type=Path)
    ap.add_argument("--timing", type=int, default=0, help="only measure N fresh invocations")
    args = ap.parse_args()
    if os.name != "posix" or not 0 <= args.timing <= 100:
        ap.error("requires POSIX; --timing must be between 1 and 100 when measuring")
    with tempfile.TemporaryDirectory(prefix="yv-d10-") as directory:
        s = Session(args.compiler.resolve(strict=True), Path(directory).resolve())
        if args.timing:
            timing(s, args.timing)
        else:
            for group in [selection, imports, execution]:
                group(s)
                print(f"{group.__name__}: ok ({s.invocations} processes, {s.cases} cases cumulative)",
                      flush=True)


if __name__ == "__main__":
    main()

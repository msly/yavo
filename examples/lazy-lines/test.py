"""Public CLI acceptance. Run with YAVO=/path/to/yavo python3 examples/lazy-lines/test.py."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
YAVO = os.environ.get("YAVO", "yavo")
MAIN = HERE / "main.yv"


def run(*args, data=b"", expected=0):
    result = subprocess.run(args, input=data, capture_output=True, timeout=120)
    if result.returncode != expected:
        raise AssertionError((args, result.returncode, result.stdout[:500], result.stderr[:500]))
    return result


class LazyLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.binary = cls.root / ("demo.exe" if os.name == "nt" else "demo")
        run(YAVO, "check", MAIN)
        run(YAVO, "build", MAIN, "--release", "-o", cls.binary)

    def test_pairs(self):
        # input, limit, substring, expected output, exclusive lazy byte offset
        cases = [
            (b"", 1, "", b"", 0),
            (b"\n", 2, "", b"\n", 1),
            (b"\n\n", 2, "", b"\n\n", 2),
            (b"a\n\nb\n", 9, "", b"a\n\nb\n", 5),
            (b"a\r\n\r\nb", 9, "", b"a\n\nb\n", 6),
            (b"a\rb\r", 9, "", b"a\rb\r\n", 4),
            (b"\r\r\n", 9, "", b"\r\n", 3),
            (b"no\nmatch", 1, "absent", b"", 8),
            (b"a\nb\nc", 0, "a", b"", 0),
            (b"a\nb\nc", 1, "b", b"b\n", 4),
            (b"a\nb\nc", 1, "c", b"c\n", 5),
            (b"a\r\nb\nb\rc\nb\n", 2, "b", b"b\nb\rc\n", 9),
            ("猫\r\n犬\n".encode(), 1, "猫", "猫\n".encode(), 5),
            (b"ERROR\n" * 10 + b".\n" * 999_990, 10, "ERROR", b"ERROR\n" * 10, 60),
        ]
        for i, (data, limit, needle, output, offset) in enumerate(cases):
            for mode in ("lazy", "eager"):
                with self.subTest(case=i, mode=mode):
                    r = run(self.binary, mode, str(limit), needle, data=data)
                    consumed = offset if mode == "lazy" or not limit else len(data)
                    self.assertEqual(r.stdout, output)
                    self.assertEqual(r.stderr, f"split_bytes={consumed} input_bytes={len(data)}\n".encode())

    def test_invalid_input(self):
        for mode in ("lazy", "eager"):
            # readAll validates even a suffix past the first match.
            r = run(self.binary, mode, "1", "a", data=b"a\n\xff", expected=3)
            self.assertEqual(r.stdout, b"")
            self.assertEqual(r.stderr, b"could not read UTF-8 input\n")
            run(self.binary, mode, "-1", "a", expected=2)

    def test_allocation_contract(self):
        for name, effect in (("lazy", "no_alloc"), ("eager", "may_alloc"), ("execute", "may_alloc")):
            report = json.loads(run(YAVO, "allocations", name, "--file", MAIN, "--json").stdout)
            self.assertEqual(report["status"], effect)
            self.assertFalse(report["has_unknown"])

    def test_only_the_input_is_borrowed(self):
        shutil.copyfile(HERE / "cursor.yv", self.root / "cursor.yv")
        case = self.root / "borrow.yv"
        start = r'''use cursor
fn main() {
    var text = "hello\nworld\n".toString()
    var pos = Cursor{}
    let first = cursor.next(text, &pos) ?? return
'''
        case.write_text(start + '''    let second = cursor.next(text, &pos) ?? return
    println(first)
    println(second)
    text.push("!")
}
''', encoding="utf-8")
        run(YAVO, "check", case)
        case.write_text(start + '''    text.push("!")
    println(first)
}
''', encoding="utf-8")
        rejected = run(YAVO, "check", case, "--json", expected=1)
        self.assertEqual(json.loads(rejected.stdout)["diagnostics"][0]["code"], "E0102")


if __name__ == "__main__":
    unittest.main()

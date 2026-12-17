"""Run with the D6 compiler and a built probe, not with the two sample CLIs."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

compiler, binary = (str(Path(x).resolve()) for x in sys.argv[1:])
probe = Path(__file__).with_name("probe.yv")
source = probe.read_text()
subprocess.run([compiler, "check", probe], check=True, timeout=10)
bad = [
    ("argv, &i, &n", "argv, i, &n", b"E0001"),
    ("argv, &i, &n", "argv, &i, &i", b"E0102"),
    ("&n, lo, hi", "&n, false, hi", b"E0001"),
    ("&n, lo, hi", "&n, lo", b"E0012"),
]
with tempfile.TemporaryDirectory(prefix="yv-args-") as tmp:
    for old, new, code in bad:
        path = Path(tmp) / "bad.yv"
        path.write_text(source.replace(old, new, 1))
        test = subprocess.run([compiler, "check", path], capture_output=True, timeout=10)
        assert test.returncode and code in test.stderr, (old, new, test)

passed = 0


def check(argv, code, out=b"", err=b"", target=subprocess.PIPE):
    global passed
    result = subprocess.run([binary, *argv], stdout=target, stderr=subprocess.PIPE, timeout=5)
    assert (result.returncode, result.stdout, result.stderr) == (code, out, err), (argv, result)
    passed += 1


newline = os.linesep.encode()
for flag in ("--help", "-h"):
    check([flag], 0, b"probe\n")
if Path("/dev/full").exists():
    with open("/dev/full", "wb") as full:
        check(["--help"], 2, None, b"error: write" + newline, full)
for items in ([], ["x", "--"], [""], ["--", "--", "1"], ["--", "-j", "2"]):
    check(items, 0, (b"stop=2" if items[:1] == ["--"] else b"stop=1") + newline)
for items in (["-j"], ["-"], ["--help", "x"]):
    check(items, 2, err=b"usage: probe" + newline)
for text in ("", "--", "-1", "-0", "+1", "2 ", " 2", "1_0", "１２", "0x10", "9" * 50,
             "9223372036854775808"):
    check(["-j", text], 2, err=b"usage: probe" + newline)
for text in ("0", "00000000", "0002", "16", "9223372036854775807"):
    for rest in ([], ["--", "--"], ["--jobs", "2"]):
        pos = 4 if rest[:1] == ["--"] else 3
        check(["-j", text, *rest], 0, f"value={int(text)} stop={pos}".encode() + newline)
print(f"std/args: {passed} process cases, {len(bad)} compiler rejects")

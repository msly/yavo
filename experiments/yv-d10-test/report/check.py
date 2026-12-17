"""Offline Linux reporter regression. Python and cc are fixture tools only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCHEMA = "yavo-test/v1"


def verify(exe):
    def output(mode):
        result = subprocess.run([exe, mode], capture_output=True, timeout=10)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        assert not result.stderr, result.stderr
        return result.stdout

    raw = output("json")
    assert raw == output("json") and raw.endswith(b"\n")
    rows = [json.loads(line) for line in raw.split(b"\n")[:-1]]
    assert all(row["schema"] == SCHEMA for row in rows)
    assert [row["event"] for row in rows] == ["case"] * 3 + ["summary"]
    first, bad, cut, summary = rows
    assert first == dict(schema=SCHEMA, event="case", path="a test.yv", status="pass",
                         stage="run", code=0, signal=0, duration_ms=12,
                         stdout_encoding="utf8", stderr_encoding="utf8", stdout="", stderr="",
                         out_truncated=False, err_truncated=False)
    assert bad["path"] == 'b"\n名.yv' and bad["stage"] == "compile"
    assert bad["status"] == "compile_fail" and bad["code"] == 1
    assert bad["stdout_encoding"] == "hex" and bad["stdout"] == bytes(range(256)).hex()
    assert bad["stderr_encoding"] == "utf8" and bad["stderr"] == 'Ω:\tE0001\r\n"\\\0'
    assert cut["status"] == "output_limit" and cut["code"] == 0
    assert cut["err_truncated"] and not cut["out_truncated"]
    assert cut["stderr_encoding"] == "hex" and cut["stderr"] == "41" * 65535 + "f0"
    assert summary == dict(schema=SCHEMA, event="summary", total=3, passed=1, failed=2)
    assert json.loads(output("error")) == dict(schema=SCHEMA, event="error", message='no "files"\r\n')
    human = output("human")
    assert human.startswith(b'PASS "a test.yv" (12 ms)\nFAIL ')
    assert bad["stderr"].encode() in human and b"--- stderr (hex) (truncated) ---" in human
    assert human.endswith(b"tests: 3, 1 passed, 2 failed\n")

    # Close the read end before spawn: EPIPE must propagate from all three APIs.
    for mode in ("json", "human", "error", "summary"):
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as sink:
            result = subprocess.run([exe, mode], stdout=sink, stderr=subprocess.PIPE, timeout=10)
        assert result.returncode == 2 and not result.stderr, (mode, result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--sanitize", action="store_true")
    options = parser.parse_args()
    yavo = options.compiler.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="yv report ") as tmp:
        here = Path(tmp)
        for src in (ROOT / "selfhost").glob("*.yv"):
            shutil.copyfile(src, here / src.name)
        shutil.copyfile(HERE / "probe.yv", here / "probe.yv")
        subprocess.run([yavo, "check", "probe.yv"], cwd=tmp, check=True)
        subprocess.run([yavo, "emit-c", "probe.yv", "-o", "report.c"], cwd=tmp, check=True)
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                 "-fno-omit-frame-pointer", "-no-pie"] if options.sanitize else []
        subprocess.run(["cc", "-std=c17", "-O1", "-DYV_ALLOC_CHECK", *flags, "-I",
                        ROOT / "compiler/runtime", "report.c", "-o", "probe", "-pthread", "-lm"],
                       cwd=tmp, check=True)
        verify(here / "probe")
    print("PASS: deterministic NDJSON, captured bytes, truncation, human diagnostics, 4 EPIPE paths")


if __name__ == "__main__":
    main()

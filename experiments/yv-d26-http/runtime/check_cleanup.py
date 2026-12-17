"""Compile-only check of the D5 cleanup diagnostic on D26's typed caller."""
from pathlib import Path
import runpy
import sys
import tempfile

HERE = Path(__file__).resolve().parent
D5 = runpy.run_path(str(HERE.parents[1] / "yv-d5-diagnostic" / "check.py"))


def main(compiler):
    example = HERE.parents[2] / "examples/loopback-json/main.yv"
    original = example.read_text(encoding="utf-8")
    call = "try http.closeListener(&listener)"
    if original.count(call) != 1:
        raise AssertionError("expected one explicit close in loopback-json")
    D5["run"](compiler, "check", example)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "main.yv"
        changed = original.replace(call, "@defer http.closeListener(&listener)")
        D5["reject"](compiler, src, changed, D5["HINT"])
        D5["reject"](compiler, src, "fn main() { @defer http.closeListener }", D5["PLAIN"])
    print("loopback-json: typed close accepted; defer hint and control match text + JSON spans")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))

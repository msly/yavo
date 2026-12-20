#!/usr/bin/env python3
"""Verify the project CSV cross-module borrow/try composition fixtures."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("compiler", type=Path)
    history = cli.add_mutually_exclusive_group()
    history.add_argument("--baseline", action="store_true")
    history.add_argument("--review-baseline", action="store_true")
    cli.add_argument("--receipt", type=Path)
    args = cli.parse_args()
    yavo = args.compiler.resolve()
    records = []
    # Use the exact producer used by the real CSV lookup. Stage one small,
    # self-contained project instead of keeping a second library definition.
    project = tempfile.TemporaryDirectory(prefix="yavo-composition-src-")
    work = Path(project.name)
    for source in HERE.glob("*.yv"):
        shutil.copyfile(source, work / source.name)
    (work / "lib").mkdir()
    shutil.copyfile(HERE / "lib/stats.yv", work / "lib/stats.yv")
    shutil.copyfile(HERE.parent / "lib/views.yv", work / "lib/views.yv")

    def run(command, expected, prefix=None):
        command = [str(part) for part in command]
        p = subprocess.run(command, cwd=work, capture_output=True, encoding="utf-8", timeout=120)
        rec = {"argv": command, "exit": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
        records.append(rec)
        if p.returncode != expected or (prefix is not None and prefix not in (p.stdout + p.stderr)):
            raise AssertionError((expected, prefix, rec))
        return p

    def diagnostic(source, code, needle, line, column):
        line += 1  # Dedicated stats import after the original producer import.
        prefix = f"{source}:{line}:{column}: {code}:"
        plain = run([yavo, "check", source], 1, prefix)
        assert needle in plain.stderr, plain.stderr
        raw = run([yavo, "check", source, "--json"], 1).stdout
        payload = json.loads(raw)
        assert payload["error_count"] == 1 and len(payload["diagnostics"]) == 1, payload
        item = payload["diagnostics"][0]
        assert (item["file"], item["line"], item["column"], item["code"]) == (
            source, line, column, code
        ), payload
        assert needle in item["message"], payload
        with tempfile.TemporaryDirectory(prefix="yavo-composition-reject-") as tmp:
            for mode, name in (("emit-c", "out.c"), ("build", "out.exe")):
                output = Path(tmp) / name
                failed = run([yavo, mode, source, "-o", output], 1, prefix)
                assert needle in failed.stderr and not output.exists(), failed.stderr

    try:
        with tempfile.TemporaryDirectory(prefix="yavo-composition-") as tmp:
            sources = ["staged", "explicit", "order_staged", "inline", "order_inline", "nominal", "reuse"]
            if not (args.baseline or args.review_baseline):
                sources.append("tagged")
            for source in sources:
                if (args.baseline or args.review_baseline) and source == "nominal":
                    diagnostic(source + ".yv", "E0001", "cannot infer every type argument",
                               9, 26)
                    continue
                if args.baseline and source == "reuse":
                    continue  # Reuse projection did not exist in that historical compiler.
                if args.baseline and source in {"inline", "order_inline"}:
                    diagnostic(source + ".yv", "E0001", "cannot infer every type argument",
                               5 if source == "inline" else 17, 18)
                    continue
                output = Path(tmp) / (source + ".exe")
                run([yavo, "check", source + ".yv"], 0)
                success = json.loads(run([yavo, "check", source + ".yv", "--json"], 0).stdout)
                assert success["error_count"] == 0 and success["diagnostics"] == [], success
                assert [entry["path"] for entry in success["sources"]] == [
                    source + ".yv", "lib/views.yv", "lib/stats.yv"
                ], success
                run([yavo, "emit-c", source + ".yv", "-o", str(output) + ".c"], 0)
                run([yavo, "build", source + ".yv", "-o", output], 0)
                executed = run([output], 0)
                assert executed.stdout == ("9\n10\n" if source.startswith("order") else ""), executed.stdout
                assert executed.stderr == "", executed.stderr
        if not (args.baseline or args.review_baseline):
            diagnostic("tagged_priority.yv", "E0010", "unknown local 'missing_first'", 5, 47)
            diagnostic("tagged_mutation.yv", "E0102", "a live reference or view", 7, 11)
        if not args.baseline:
            diagnostic("first_mutation.yv", "E0102", "a live reference or view", 7, 11)
            diagnostic("first_escape.yv", "E0303", "points into a local", 6, 18)
        diagnostic("mutation.yv", "E0102", "a live reference or view", 7, 11)
        diagnostic("escape.yv", "E0303", "points into a local", 6, 12)
        diagnostic("priority_staged.yv", "E0010", "unknown local 'missing'", 5, 41)
        diagnostic("wrong_error_staged.yv", "E0001", "expected int, found CsvError", 4, 16)
        if args.baseline:
            for (source, line) in [("priority", 5), ("wrong_error", 4), ("earlier_error", 5)]:
                diagnostic(source + ".yv", "E0001", "cannot infer every type argument", line, 18)
        else:
            diagnostic("priority.yv", "E0010", "unknown local 'missing'", 5, 49)
            diagnostic("wrong_error.yv", "E0001", "expected int, found CsvError", 4, 24)
            diagnostic("earlier_error.yv", "E0010", "unknown local 'missing'", 5, 32)
    finally:
        project.cleanup()
        if args.receipt:
            args.receipt.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"{len(records)} compiler and runtime invocations passed")


if __name__ == "__main__":
    main()

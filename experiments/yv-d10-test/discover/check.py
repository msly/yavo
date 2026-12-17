"""Linux test-only selector probe; no test file is compiled or executed by discovery.

Run python3 experiments/yv-d10-test/discover/check.py /absolute/path/to/yavo
from this checkout. Supply --sanitize for generated-C ASan/UBSan.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def check(probe, project):
    count = 0

    def expect(*files, error=None, names=()):
        nonlocal count
        run = subprocess.run([probe, *files], cwd=project, timeout=10, capture_output=True)
        stdout = b"".join(name.encode() + b"\n" for name in names)
        stderr = b"" if error is None else error.encode() + b"\n"
        if (run.returncode, run.stdout, run.stderr) != (0 if error is None else 2, stdout, stderr):
            raise AssertionError((files, run, stdout, stderr))
        count += 1

    local = "expected a local .yv basename without separators, colon or control characters"
    regular = "expected regular test file (no links): "
    (project / "nested").mkdir()
    (project / "nested/ignored_test.yv").touch()
    (project / "explicit only.yv").touch()
    (project / "looks_test.yv.bak").touch()
    (project / "bad-link").symlink_to("../missing")
    expect(error="no *_test.yv files in current directory")
    for path in ("", ".yv", "./", "a.yv.bak", "../probe.yv", "././probe.yv",
                 "nested/ignored_test.yv", "/probe.yv", "a\\b.yv", "C:a.yv",
                 "a\ny.yv", "a\t.yv", "a\x7f.yv"):
        expect(path, error=local)
    expect("missing.yv", error="cannot inspect test file: missing.yv")
    expect("./explicit only.yv", "explicit only.yv", error="duplicate test file: explicit only.yv")
    tests = ["项_test.yv", "é_test.yv", "a b_test.yv", "-dash_test.yv", "Z_test.yv"]
    for name in tests:
        (project / name).touch()
    expect(*tests, names=sorted(tests))
    expect("./explicit only.yv", "./Z_test.yv", names=["Z_test.yv", "explicit only.yv"])
    expect(names=sorted(tests))

    # The first two full pages have no matches. Then put matches on both
    # sides of two page boundaries and compare the *entire* ordered list.
    for i in range(2050):
        (project / f"!{i:05d}").touch()
    expect(names=sorted(tests))
    more = [f"x{i:05d}_test.yv" for i in reversed(range(2050))]
    for name in more:
        (project / name).touch()
    expect(names=sorted(tests + more))

    # Invalid entries sorting after valid files still invalidate selection
    # before any caller can run a partial set.
    for kind in ("directory", "fifo", "external-link", "dangling-link"):
        name = "齐_" + kind + "_test.yv"
        entry = project / name
        if kind == "directory":
            entry.mkdir()
        elif kind == "fifo":
            os.mkfifo(entry)
        else:
            entry.symlink_to("../probe.yv" if kind == "external-link" else "../missing.yv")
        expect(error=regular + name)
        expect("Z_test.yv", name, error=regular + name)
        expect("Z_test.yv", names=["Z_test.yv"])
        entry.rmdir() if kind == "directory" else entry.unlink()

    (project / "bad\nname_test.yv").touch()
    expect(error=local)
    (project / "bad\nname_test.yv").unlink()
    (project / os.fsdecode(b"\xff_test.yv")).touch()
    expect(error="cannot enumerate tests in current directory")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yavo", type=Path)
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yv discovery ") as directory:
        work = Path(directory)
        shutil.copyfile(ROOT / "selfhost/test_discover.yv", work / "test_discover.yv")
        shutil.copyfile(HERE / "probe.yv", work / "probe.yv")
        subprocess.run([args.yavo.resolve(), "emit-c", "probe.yv", "-o", "probe.c"],
                       cwd=work, check=True, timeout=30)
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                 "-fno-omit-frame-pointer", "-no-pie"] if args.sanitize else []
        subprocess.run(["cc", "-std=gnu11", "-O1", "-DYV_ALLOC_CHECK", *flags,
                        "-I", ROOT / "compiler/runtime", "probe.c", "-pthread", "-lm", "-o", "probe"],
                       cwd=work, check=True, timeout=60)
        project = work / "sample project"
        project.mkdir()
        count = check(work / "probe", project)
        print(f"PASS discovery: {count} checks, 2055 matching files; sanitize={args.sanitize}")


if __name__ == "__main__":
    main()

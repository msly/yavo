"""Run an already-built probe (debug/release, alloc-check or sanitizers)."""
import argparse
import errno
import os
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory


def reject_bad_calls(compiler, root):
    cases = {
        'let _ = fs.dirPage("x")': 'E0012',
        'let _ = fs.dirPage("x", 1)': 'E0001',
        'let _ = fs.pathKind(1)': 'E0001',
        'let _ = walk.start(1)': 'E0001',
        'let it = walk.start(".")\nlet _ = walk.next(&it)': 'E0014',
        'var it = walk.start(".")\nlet _ = walk.next(it)': 'E0001',
        'let s: String = fs.dirPage(".", "") catch _ { return }': 'E0001',
    }
    source = root / "reject.yv"
    for body, expected in cases.items():
        source.write_text("use std/{fs, walk}\nfn main() {\n" + body + "\n}\n", encoding="utf-8")
        p = subprocess.run([compiler, "check", source], capture_output=True, timeout=20)
        if p.returncode != 1 or expected.encode() not in p.stderr:
            raise AssertionError((body, expected, p.returncode, p.stderr[:500]))
    print(f"{compiler.name}: {len(cases)} compile rejections passed")


def exercise(binary, root):
    tested = 0

    def expect(rows, *args, low_fds=False):
        nonlocal tested
        opts = {}
        if low_fds and os.name == "posix":
            import resource
            limit = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
            opts["preexec_fn"] = lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (24, limit))
        p = subprocess.run([binary, *args], cwd=root, capture_output=True, timeout=20, **opts)
        expected = b"".join((row + "\n").encode() for row in rows)
        if (p.returncode, p.stdout, p.stderr) != (0, expected, b""):
            mismatch = next((i for i, (x, y) in enumerate(zip(expected, p.stdout)) if x != y),
                            min(len(expected), len(p.stdout)))
            raise AssertionError((args, p.returncode, mismatch, expected[mismatch:mismatch+100],
                                  p.stdout[mismatch:mismatch+100], p.stderr[:500]))
        tested += 1

    tree = root / "tree"
    tree.mkdir()
    (tree / "a").mkdir()
    (tree / "a" / "child").touch()
    (tree / "empty").mkdir()
    for name in ("a!", "b", ".hidden", "with spaces", "雪", "🙂"):
        (tree / name).touch()
    rows = ["file tree/" + n for n in (".hidden", "a/child", "a!", "b", "with spaces", "雪", "🙂")]
    expect(rows, "walk", "tree")
    expect(rows, "walk", "tree/")
    expect(["file tree/b"], "walk", "tree/b")
    expect([], "walk", "tree/empty")
    expect(["tree/a/child", "tree/.hidden"], "first", "tree")
    expect(["page error"], "page", "tree/b", "")
    expect(["error -2 "], "walk", "")
    expect(["error -2 bad\0path"], "invalid", "_")
    expect([f"error {errno.ENOENT} missing"], "walk", "missing")

    names = [f"n{x:04}" for x in range(2067)]
    wide = root / "wide"
    wide.mkdir()
    order = names[:]
    random.Random(704).shuffle(order)
    for name in order:
        (wide / name).touch()
    for start in (0, 1024, 2048, len(names)):
        expect(names[start:start + 1024], "page", "wide", names[start - 1] if start else "")
    expect(["file wide/" + n for n in names], "walk", "wide")
    expect(["wide/n0001", "wide/n0000"], "first", "wide")
    # A full page does not imply there will be another file.
    for name in names[2048:]:
        (wide / name).unlink()
    expect(["file wide/" + n for n in names[:2048]], "walk", "wide")

    if os.name == "posix":
        os.mkfifo(tree / "pipe")
        (tree / "link").symlink_to("a")
        (tree / "a" / "cycle").symlink_to("..")
        (tree / "dangling").symlink_to("no-such-file")
        (tree / "f").symlink_to("b")
        expect(rows, "walk", "tree")
        for name in ("link", "link/", "link/.", "link/child", "a/cycle", "f", "dangling", "pipe"):
            expect([], "walk", "tree/" + name)
        expect(["page error"], "page", "tree/link/", "")

        # The failed subtree must not hide or reorder later siblings.
        if os.geteuid() != 0:
            denied = tree / "denied"
            denied.mkdir()
            denied.chmod(0)
            try:
                failure = f"error {errno.EACCES} tree/denied"
                expect(rows[:4] + [failure] + rows[4:], "walk", "tree")
                expect([failure], "walk", "tree/denied")
            finally:
                denied.chmod(0o700)
                denied.rmdir()
        else:
            print("permission probe skipped as root")
        deep = ["deep"] + ["a"] * 120
        leaf = root.joinpath(*deep, "leaf")
        leaf.parent.mkdir(parents=True)
        leaf.touch()
        expect(["file " + "/".join(deep) + "/leaf"], "walk", "deep", low_fds=True)
    if sys.platform == "linux":
        invalid = tree / "bad"
        invalid.mkdir()
        (invalid / "ok").touch()
        raw = os.fsencode(invalid) + b"/invalid-\xff"
        with open(raw, "xb"):
            pass
        expect(rows[:4] + ["error -1 tree/bad"] + rows[4:], "walk", "tree")
    print(f"{binary.name}: {tested} walk checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, help="also test rejected calls")
    parser.add_argument("probes", type=Path, nargs="+")
    args = parser.parse_args()
    if args.compiler:
        with TemporaryDirectory() as temp:
            reject_bad_calls(args.compiler.resolve(), Path(temp).resolve())
    for binary in args.probes:
        with TemporaryDirectory() as temp:
            exercise(binary.resolve(), Path(temp).resolve())

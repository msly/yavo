"""Independent stdin oracle: compare both Yavo CLIs, without reading their source."""
import argparse
from itertools import groupby
from pathlib import Path
import random
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
APPS = ROOT / "examples/adjacent"


def check(root, yavo, work):
    rand = random.Random(2147483647)
    lo, hi = -(1 << 63), (1 << 63) - 1
    bank = [lo, lo + 1, -200, -1, 0, 1, 4, 900, hi - 1, hi]
    cases = [[], [7], [2, 2, 5, 5, 5, 1, 9], bank, bank[::-1], [lo] * 80, [hi] * 80]
    for i in range(162):
        vals = rand.choices(bank, k=rand.randrange(45))
        cases.append(sorted(vals) if i % 3 == 0 else vals)
    malformed = [
        (b"2 1 nope", 2, b"invalid integer at field 3\n"),
        (b"broken 2", 2, b"invalid integer at field 1\n"),
        (b"1 9223372036854775808", 2, b"invalid integer at field 2\n"),
        (b"-9223372036854775809", 2, b"invalid integer at field 1\n"),
        (b"2 1 \xff", 3, b"could not read UTF-8 input\n"),
    ]

    for mode in ("debug", "release"):
        binaries = {}
        for app in ("order_check", "rle"):
            binary = work / (app + "-" + mode)
            p = subprocess.run(
                [yavo, "build", root / (app + ".yv"), "-o", binary, *(["--release"] if mode == "release" else [])],
                cwd=work, capture_output=True, timeout=300,
            )
            if p.returncode or p.stderr:
                raise AssertionError((app, mode, p))
            binaries[app] = binary

        def verify(app, data, want):
            p = subprocess.run([binaries[app]], cwd=work, input=data, capture_output=True, timeout=5)
            if (p.returncode, p.stdout, p.stderr) != want:
                raise AssertionError((mode, app, data, p, want))

        for vals in cases:
            tokens = [("+" + str(n) if n >= 0 and (i % 5 == 1) else str(n))
                      for i, n in enumerate(vals)]
            data = ("\r\n " + " \t".join(tokens) + "\t\n").encode()
            first = next(((i, a, b) for i, (a, b) in enumerate(zip(vals, vals[1:]), 1) if a > b), None)
            want = (0, b"ok\n", b"") if first is None else (1, b"", ("pair %d: %d > %d\n" % first).encode())
            verify("order_check", data, want)
            groups = "".join(f"{n} {sum(1 for _ in group)}\n" for n, group in groupby(vals))
            verify("rle", data, (0, groups.encode(), b""))

        for data, code, error in malformed:
            for app in binaries:
                verify(app, data, (code, b"", error))
        print(mode + ":", len(cases), "valid inputs and", len(malformed), "malformed input controls, on each CLI", flush=True)

    print("A4 two independent CLI oracles passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yavo-a4-oracle-") as tmp:
        check(APPS, args.compiler.resolve(), Path(tmp))

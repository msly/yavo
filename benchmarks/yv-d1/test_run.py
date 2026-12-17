"""Harness controls: no compiler, network or busy benchmarks required."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import cases
import run


def trials(count=6):
    return [[{"arm": arm, "ms": (120 if arm == "before" else 90) + i,
              "rss_kib": 4096, "foreign_builds": [], "other_busy_cores": 0.0}
             for arm in run.ARMS[::1 if i % 2 == 0 else -1]] for i in range(count)]


class BenchTests(unittest.TestCase):
    def test_freeze(self):
        self.assertEqual(run.perf.digest(cases.GOLDEN), run.GOLDEN)
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            cases.write_inputs(folder)
            self.assertEqual((folder / "crlf").read_bytes().count(b"\r\n"), 5)
            self.assertEqual((folder / "large").stat().st_size, 46_792_759)
            with (folder / "large").open("rb") as f:
                self.assertEqual(sum(1 for line in f), 1_048_578)
            (folder / "crlf").chmod(0o600)
            data = (folder / "crlf").read_bytes()
            (folder / "crlf").write_bytes(b"X" + data[1:])
            with self.assertRaisesRegex(ValueError, "frozen input changed"):
                cases.verify_inputs(folder)

    def test_stdout_stderr_status(self):
        expected = cases.manifest()["invalid"]
        for rc, out, err in ((0, b"", b"error: read\n"), (1, b"partial", b"error: read\n"),
                             (1, b"", b"error: read")):
            with self.assertRaisesRegex(RuntimeError, "wrong result"):
                cases.compare("invalid", subprocess.CompletedProcess([], rc, out, err), expected)

    def test_pairs(self):
        p = trials()
        stats = run.summary(p)
        self.assertEqual(stats["before"]["ms"]["median"], 122.5)
        self.assertEqual(stats["after"]["ms"]["mad"], 1.5)
        self.assertAlmostEqual(stats["elapsed_reduction_pct"], 100 * 30 / 122.5)
        self.assertFalse(stats["inconclusive"])
        with self.assertRaisesRegex(RuntimeError, "five"):
            run.summary(p[:4])
        p[3].reverse()
        with self.assertRaisesRegex(RuntimeError, "order"):
            run.summary(p)

    def test_noisy_kept(self):
        p = trials()
        p[0][0].update(other_busy_cores=.75)
        p[1][0].update(foreign_builds=["zig"])
        p[2][0].update(rss_kib=0)
        for pair in p[::2]:
            pair[0].update(ms=250)
        stats = run.summary(p)
        self.assertEqual(len(stats["inconclusive"]), 4)
        self.assertEqual(stats["before"]["ms"]["max"], 250)


if __name__ == "__main__":
    unittest.main()

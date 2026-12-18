#!/usr/bin/env python3
"""Checks for the long-cache-path driver's staging fixture."""
from pathlib import Path
import sys
import tempfile
import unittest

import cache_longpath

sys.path.insert(0, str(cache_longpath.ROOT / "selfhost"))
import bootstrap


class CacheLongPathFixtureTests(unittest.TestCase):
    def test_copies_bootstrap_dependency_set_without_replacing_probe(self):
        source_dir = cache_longpath.ROOT / "selfhost"
        expected = set(bootstrap.COMPILER_PARTS) - {bootstrap.COMPILER_ENTRY}
        self.assertIn("fmt_cli.yv", expected)
        self.assertIn("test_options.yv", expected)
        self.assertIn("fmt_layout.yv", expected)
        with tempfile.TemporaryDirectory() as output:
            pure = Path(output)
            probe = pure / "main.yv"
            sentinel = b"use driver\nfn main() {}\n"
            probe.write_bytes(sentinel)
            inputs = {}
            cache_longpath.stage_driver_sources(pure, inputs)

            self.assertEqual(probe.read_bytes(), sentinel)
            self.assertEqual({path.name for path in pure.iterdir()}, expected | {probe.name})
            self.assertEqual(set(inputs), {str(source_dir / name) for name in expected})
            for name in expected:
                with self.subTest(module=name):
                    source = source_dir / name
                    self.assertEqual((pure / name).read_bytes(), source.read_bytes())
                    self.assertEqual(inputs[str(source)], cache_longpath.support.identity(source))


if __name__ == "__main__":
    unittest.main(verbosity=2)

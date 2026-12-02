#!/usr/bin/env python3
"""Unit checks for tools/seed/seed.py that need no compiler and no network."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import seed  # noqa: E402


def touch_tool(directory: Path, name: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (name + (".exe" if os.name == "nt" else ""))
    path.write_bytes(b"")
    path.chmod(0o755)


class SeedTests(unittest.TestCase):
    def test_lock_has_version_and_entries(self):
        version, entries = seed.parse_lock(seed.LOCK.read_text(encoding="utf-8"))
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertIn(seed.host_key(), entries)
        for url, sha in entries.values():
            self.assertTrue(url.startswith("https://"))
            self.assertRegex(sha, r"^[0-9a-f]{64}$")

    def test_rust_directories_are_removed_from_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rust, other = root / "cargo-bin", root / "other"
            for tool in seed.RUST_TOOLS:
                touch_tool(rust, tool)
            touch_tool(other, "zig")
            base = {"PATH": os.pathsep.join([str(rust), str(other)]), "RUSTUP_TOOLCHAIN": "1.99.1",
                    "CARGO_HOME": str(rust), "KEEP": "1"}
            environment, record = seed.rust_free_environment(base)
            self.assertEqual(environment["PATH"], str(other))
            self.assertNotIn("RUSTUP_TOOLCHAIN", environment)
            self.assertNotIn("CARGO_HOME", environment)
            self.assertEqual(environment["KEEP"], "1")
            self.assertEqual(record["removed_path_entries"][0]["entry"], str(rust))
            self.assertEqual(set(record["reachable_after_scrub"].values()), {None})

    def test_committed_seed_record_matches_checkout(self):
        state = seed.verify_record(seed.load_record(), seed.compiler_parts())
        self.assertTrue(state["current"], state["problems"])

    def test_stale_source_hash_is_reported(self):
        record = seed.load_record()
        record["sources"][0]["sha256"] = "0" * 64
        state = seed.verify_record(record, seed.compiler_parts())
        self.assertFalse(state["current"])
        self.assertTrue(any("changed since the seed" in problem for problem in state["problems"]))

    def test_selfhost_driver_never_delegates_to_rust(self):
        driver = (seed.SELFHOST / "driver.yv").read_text(encoding="utf-8")
        for word in ("cargo", "rustc", "rustup", "compiler/target", "target/release/yavo"):
            self.assertNotIn(word, driver)
        # The only backend is the pinned Zig; a YAVO_CC override is refused by name.
        self.assertIn("YAVO_CC overrides are not supported", driver)


if __name__ == "__main__":
    unittest.main()

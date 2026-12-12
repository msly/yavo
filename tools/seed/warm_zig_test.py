"""Offline controls for global-cache selection and preservation of isolation."""

import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import warm_zig as cache


class WarmZigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name).resolve()
        self.output = self.temp / "steps"
        self.root = self.temp / "yavo-zig-runtime-v1"
        self.zig = self.temp / "test-zig"
        self.zig.write_bytes(b"zig")
        env = patch.dict(
            os.environ,
            {
                "RUNNER_TEMP": str(self.temp),
                "GITHUB_OUTPUT": str(self.output),
                "PATH": os.environ["PATH"],
            },
            clear=True,
        )
        profile = patch.object(cache, "native_digest", return_value="f" * 64)
        profile.start()
        self.addCleanup(profile.stop)
        env.start()
        self.addCleanup(env.stop)

    def select(self, hit=True, publish=False):
        with (
            patch.dict(
                os.environ,
                {
                    "YAVO_ZIG_HIT": str(hit).lower(),
                    "YAVO_ZIG_PUBLISH": str(publish).lower(),
                },
            ),
            patch.object(cache, "toolchain", return_value=self.zig),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.output.unlink(missing_ok=True)
            cache.ci()
            return dict(
                line.split("=", 1)
                for line in self.output.read_text(encoding="utf-8").splitlines()
            )

    @staticmethod
    def prime(zig, modes, env):
        directory = Path(env["ZIG_GLOBAL_CACHE_DIR"])
        (directory / "o").mkdir()
        (directory / "o" / "lib.a").write_bytes(b"data")

    def prepare(self):
        with patch.object(cache, "warm", side_effect=self.prime) as warm:
            receipt = self.select(False, True)
            warm.assert_called_once()
        self.assertEqual(receipt["state"], "primed")
        self.assertEqual(len(receipt["digest"]), 64)
        return receipt

    def fallback(self):
        result = self.select(True, True)
        self.assertEqual(result["state"], "fallback")
        self.assertEqual(result["digest"], "")
        folder = Path(result["directory"])
        self.assertEqual(folder.parent, self.temp)
        self.assertEqual(list(folder.iterdir()), [])

    def test_verified_restore_skips_priming(self):
        first = self.prepare()
        with patch.object(cache, "warm") as warm:
            result = self.select(True, True)
            warm.assert_not_called()
        self.assertEqual(result, dict(first, state="restored"))

    def test_read_only_miss_does_not_publish(self):
        with patch.object(cache, "warm") as warm:
            result = self.select(False, False)
            warm.assert_not_called()
        self.assertFalse(self.root.exists())
        self.assertEqual(result["state"], "cold")

    def test_mismatched_native_profile_falls_back(self):
        self.prepare()
        with patch.object(cache, "native_digest", return_value="0" * 64):
            self.fallback()

    def test_existing_directory_wins(self):
        with (
            patch.dict(os.environ, {"ZIG_GLOBAL_CACHE_DIR": "directory with spaces"}),
            patch.object(cache, "warm") as warm,
        ):
            result = self.select(False, True)
            warm.assert_not_called()
        self.assertEqual(result["state"], "explicit")
        self.assertEqual(result["directory"], "directory with spaces")
        self.assertFalse(self.root.exists())

    def test_modified_same_size_file_cannot_be_used(self):
        self.prepare()
        (self.root / "global/o/lib.a").write_bytes(b"edit")
        self.fallback()

    def test_missing_extra_renamed_or_empty_data_cannot_be_used(self):
        self.prepare()
        p = self.root / "global/o/lib.a"
        extra = p.with_name("extra.a")
        extra.write_bytes(p.read_bytes())
        self.fallback()
        p.unlink()
        self.fallback()
        extra.unlink()
        self.fallback()

    def test_link_cannot_replace_cached_object(self):
        self.prepare()
        p = self.root / "global/o/lib.a"
        p.unlink()
        target = self.temp / "elsewhere"
        target.write_bytes(b"data")
        try:
            p.symlink_to(target)
        except OSError as e:
            self.skipTest(str(e))
        self.fallback()
        self.assertEqual(target.read_bytes(), b"data")

    def test_all_identity_inputs_invalidate(self):
        self.prepare()
        note = self.root / "snapshot.json"
        original = json.loads(note.read_bytes())
        for k in (
            "schema",
            "image",
            "host",
            "native",
            "lock",
            "zig",
            "recipe",
            "modes",
        ):
            with self.subTest(key=k):
                altered = json.loads(json.dumps(original))
                altered["context"][k] = "other"
                note.write_text(json.dumps(altered))
                self.fallback()
        note.write_bytes(b"invalid json")
        self.fallback()
        note.unlink()
        self.fallback()

    def test_partial_download_never_saved_as_new_snapshot(self):
        self.root.mkdir()
        stale = self.root / "unknown"
        stale.write_bytes(b"unrelated")
        with patch.object(cache, "warm") as warm:
            self.assertEqual(self.select(False, True)["state"], "fallback")
            warm.assert_not_called()
        self.assertEqual(stale.read_bytes(), b"unrelated")

    def test_warm_failure_leaves_no_publishable_snapshot(self):
        with patch.object(
            cache, "warm", side_effect=subprocess.TimeoutExpired("zig", 1)
        ):
            self.assertEqual(self.select(False, True)["state"], "fallback")
        self.assertFalse((self.root / "snapshot.json").exists())

    def test_commands_keep_default_global_and_discard_local_outputs(self):
        for user in [
            {},
            {
                "ZIG_GLOBAL_CACHE_DIR": "relative cache",
                "ZIG_LOCAL_CACHE_DIR": "user-local",
            },
        ]:
            with patch.object(subprocess, "run") as run:
                cache.warm(self.zig, cache.FLAGS, user)
            self.assertEqual(run.call_count, 4)
            for i, mode in enumerate(("release", "debug")):
                call = run.call_args_list[2 * i]
                env = call.kwargs["env"]
                self.assertEqual(call.args[0][4:6], cache.FLAGS[mode])
                self.assertNotEqual(env["ZIG_LOCAL_CACHE_DIR"], "user-local")
                self.assertFalse(call.kwargs["cwd"].exists())
                if user:
                    self.assertEqual(
                        env["ZIG_GLOBAL_CACHE_DIR"], os.path.abspath("relative cache")
                    )
                else:
                    self.assertNotIn("ZIG_GLOBAL_CACHE_DIR", env)

    def test_unmatched_zig_version_is_rejected(self):
        with (
            patch.object(cache.seed, "zig_location", return_value=self.zig),
            patch.object(subprocess, "check_output", return_value=b"0.0.0"),
            self.assertRaises(cache.seed.SeedError),
        ):
            cache.toolchain()


if __name__ == "__main__":
    unittest.main()

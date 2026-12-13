#!/usr/bin/env python3
"""Synthetic packaging controls, not a substitute for any native matrix job."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import package as pkg
import pipeline

SHA = "a" * 40
TAG = "v8.1.0"


class NativeRelease(unittest.TestCase):
    def test_release_boundary_cannot_fall_back_to_a_manual_publish(self):
        with patch.dict(pipeline.os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch",
                                              "GITHUB_REF": "refs/tags/" + TAG, "GITHUB_SHA": SHA,
                                              "YAVO_RELEASE_TAG": ""}), \
                patch.object(pkg, "source_revision", return_value=SHA), \
                patch.object(pipeline.sys, "argv", ["pipeline", "collect"]), \
                patch.object(pipeline, "collect") as collect, self.assertRaisesRegex(ValueError, "manual"):
            pipeline.main()
        collect.assert_not_called()

    def test_no_hello_or_install_only_cannot_emit_a_receipt(self):
        folder = self.root / "build" / "release"
        folder.mkdir(parents=True)
        host = "x86_64-linux"
        dry = pipeline.subprocess.CompletedProcess([], 0, b"installation only; did not run hello\\n")
        with patch.object(pipeline, "ROOT", self.root), patch.object(pkg.seed, "host_key", return_value=host), \
                patch.dict(pipeline.os.environ, {"YAVO_INSTALL_ONLY": "1", "YAVO_TEST_ZIG_ROOT": "/dummy"}), \
                patch.object(pipeline, "verify_bundle", return_value={"asset": "dummy"}), \
                patch.object(pipeline.subprocess, "run", return_value=dry) as execute, \
                self.assertRaisesRegex(ValueError, "run evidence"):
            pipeline.native(host, TAG, TAG, SHA)
        self.assertNotIn("YAVO_INSTALL_ONLY", execute.call_args.kwargs["env"])
        self.assertNotIn("YAVO_TEST_ZIG_ROOT", execute.call_args.kwargs["env"])
        self.assertFalse((folder / "smoke.json").exists())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.incoming = self.root / "incoming"
        self.dist = self.root / "dist"

    def bundle(self, host, version=TAG, sha=SHA, wrong=None):
        windows = host == "x86_64-windows"
        script = "install.ps1" if windows else "install.sh"
        files = {script: (pkg.ROOT / script).read_bytes(),
                 "toolchain.lock": pkg.seed.LOCK.read_bytes(), "LICENSE": b"example",
                 "hello.yv": (pipeline.RELEASE / "hello.yv").read_bytes(),
                 "yavo.exe" if windows else "yavo": b"synthetic test only",
                 "VERSION": f"format=yavo-native-1\nversion={version}\nhost={wrong or host}\ncommit={sha}\n".encode()}
        files["SHA256SUMS"] = "".join(f"{pkg.seed.sha256_bytes(data)}  {name}\n"
                                      for name, data in sorted(files.items())).encode()
        folder = self.incoming / f"native-{SHA}-{host}"
        archive = pkg.archive(files, folder, "yavo-" + version + "-" + pkg.HOSTS[host], windows)
        smoke = dict(version=version, host=host, commit=sha, asset=archive.name,
                     sha256=pipeline.digest(archive), hello=True)
        (folder / "smoke.json").write_text(json.dumps(smoke), encoding="utf-8")
        return archive

    def test_manual_is_always_a_snapshot(self):
        self.assertEqual(pipeline.identity("workflow_dispatch", "refs/tags/" + TAG, SHA, ""), "snapshot-" + SHA[:12])
        for event, ref, tag in (("workflow_dispatch", "refs/tags/" + TAG, TAG), ("push", "refs/tags/" + TAG, TAG),
                                ("release", "refs/tags/v0.5", "v0.5"), ("release", "refs/heads/main", TAG),
                                ("release", "refs/tags/v1.0.0", TAG), ("release", "refs/tags/../x", "../x")):
            with self.subTest(event=event, ref=ref), self.assertRaises(ValueError):
                pipeline.identity(event, ref, SHA, tag)
        self.assertEqual(pipeline.identity("release", "refs/tags/" + TAG, SHA, TAG), TAG)

    def test_nonrelease_version_cannot_collect(self):
        for version in ("trial-000000000000", "snapshot-" + SHA[:12]):
            with self.assertRaises(ValueError):
                pipeline.collect(self.incoming, self.dist, version, SHA)

    def test_old_or_external_seed_cannot_be_rebranded(self):
        (self.root / "yavo").write_bytes(b"native")
        compiler_sha = pipeline.digest(self.root / "yavo")
        seed_sha = pipeline.digest(pkg.seed.SEED_C)
        receipt = {"schema": "yavo-seed-build/1", "passed": True, "host": {"key": "x86_64-linux"},
                   "s1_sha256": compiler_sha, "s2_sha256": compiler_sha,
                   "c1": {"sha256": seed_sha}, "c2": {"sha256": seed_sha},
                   "checks": {"c1_equals_c2": True, "s1_equals_s2": True,
                              "s1_run_hello": True, "driver_built_compiler_reproduces_c1": True},
                   "bootstrapped_from": "external compiler", "seed_current": False}
        (self.root / "receipt.json").write_text(json.dumps(receipt))
        with patch.object(pkg.seed, "EXE", ""), self.assertRaisesRegex(ValueError, "fresh seed"):
            pkg.payload(self.root, False, "x86_64-linux", TAG, SHA)

    def test_all_three_and_unmodified_smoke_required(self):
        linux = self.bundle("x86_64-linux")
        self.bundle("aarch64-macos")
        with self.assertRaisesRegex(ValueError, "three native"):
            pipeline.collect(self.incoming, self.dist, TAG, SHA)
        self.bundle("x86_64-windows")
        path = linux.parent / "smoke.json"
        original = json.loads(path.read_bytes())
        for key, value in (("hello", False), ("commit", "b" * 40), ("version", "v5.4.3"),
                           ("host", "aarch64-macos"), ("sha256", "f" * 64)):
            path.write_text(json.dumps(dict(original, **{key: value})))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "smoke receipt"):
                pipeline.collect(self.incoming, self.dist, TAG, SHA)
            self.assertFalse(self.dist.exists())
        path.write_text(json.dumps(original))
        pipeline.collect(self.incoming, self.dist, TAG, SHA)
        self.assertEqual(len(list(self.dist.iterdir())), 9)
        self.assertFalse((self.dist / "smoke.json").exists())

    def test_different_commit_in_archive_rejected(self):
        bundle = self.bundle("x86_64-linux", sha="b" * 40)
        with self.assertRaisesRegex(ValueError, "SHA mismatch"):
            pipeline.verify_bundle(bundle.parent, "x86_64-linux", TAG, SHA)

    def test_wrong_host_and_corrupt_bytes_rejected(self):
        bundle = self.bundle("x86_64-linux", wrong="x86_64-windows")
        with self.assertRaisesRegex(ValueError, "host"):
            pipeline.verify_bundle(bundle.parent, "x86_64-linux", TAG, SHA)
        bundle.write_bytes(bundle.read_bytes() + b"bad")
        with self.assertRaisesRegex(ValueError, "archive hash"):
            pipeline.verify_bundle(bundle.parent, "x86_64-linux", TAG, SHA)


if __name__ == "__main__":
    unittest.main(verbosity=2)

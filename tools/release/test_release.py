#!/usr/bin/env python3
"""Synthetic packaging controls, not a substitute for any native matrix job."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import package as pkg
import pipeline
import draft

SHA = "a" * 40
TAG = "v8.1.0"
REPO = "org/yavo"
DRAFT_ID = "123"


class BundleFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.incoming = self.root / "incoming"
        self.dist = self.root / "dist"

    def bundle(self, host, version=TAG, sha=SHA, wrong=None, guide=None):
        windows = host == "x86_64-windows"
        script = "install.ps1" if windows else "install.sh"
        files = {script: (pkg.ROOT / script).read_bytes(),
                 "toolchain.lock": pkg.seed.LOCK.read_bytes(), "LICENSE": b"example",
                 "hello.yv": (pipeline.RELEASE / "hello.yv").read_bytes(),
                 "AGENTS.md": pkg.GUIDE.read_bytes() if guide is None else guide,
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


class NativeRelease(BundleFixture):
    def test_release_boundary_cannot_fall_back_to_a_manual_publish(self):
        with patch.dict(pipeline.os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch",
                                              "GITHUB_REF": "refs/tags/" + TAG, "GITHUB_SHA": SHA,
                                              "YAVO_RELEASE_TAG": "", "YAVO_DRAFT_ID": ""}), \
                patch.object(pkg, "source_revision", return_value=SHA), \
                patch.object(pipeline.sys, "argv", ["pipeline", "stage"]), \
                patch.object(pipeline, "collect") as collect, self.assertRaisesRegex(ValueError, "assembly mode"):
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

    def test_snapshot_and_draft_triggers_are_disjoint(self):
        tagged = "refs/tags/" + TAG
        branch = "refs/heads/release/native-bundles"
        for event, ref in (("workflow_dispatch", tagged), ("push", branch)):
            self.assertEqual(pipeline.identity(event, ref, SHA, ""), "snapshot-" + SHA[:12])
        self.assertEqual(pipeline.identity("workflow_dispatch", tagged, SHA, TAG, "123"), TAG)
        for event, ref, tag, draft in (("workflow_dispatch", tagged, TAG, ""),
                                       ("workflow_dispatch", tagged, "", "123"),
                                       ("workflow_dispatch", tagged, TAG, "-1"),
                                       ("workflow_dispatch", branch, TAG, "123"),
                                       ("workflow_dispatch", "refs/tags/../x", "../x", "123"),
                                       ("workflow_dispatch", tagged, "v1.0.0", "123"),
                                       ("push", branch, TAG, "123"), ("push", tagged, "", ""),
                                       ("release", tagged, TAG, "123")):
            with self.subTest(event=event, ref=ref), self.assertRaises(ValueError):
                pipeline.identity(event, ref, SHA, tag, draft)

    def test_snapshot_collects_bundled_installers_only_and_verifiable_checksums(self):
        version = "snapshot-" + SHA[:12]
        for host in pkg.HOSTS:
            self.bundle(host, version=version)
        pipeline.collect(self.incoming, self.dist, version, SHA, snapshot=True)
        for row in (self.dist / "SHA256SUMS").read_text().splitlines():
            digest, name = row.split("  ")
            self.assertEqual(digest, pipeline.digest(self.dist / name))
        self.assertEqual(len(list(self.dist.iterdir())), 7)
        self.assertFalse(list(self.dist.glob("install.*")))

    def test_prerelease_collects_seven_assets_without_a_tag_or_remote(self):
        version = "v0.7.0-rc.1"
        ref = "refs/tags/" + version
        self.assertEqual(pipeline.identity("workflow_dispatch", ref, SHA, version, DRAFT_ID), version)
        self.assertEqual(pipeline.identity("workflow_dispatch", ref, SHA, ""), "snapshot-" + SHA[:12])
        names = [self.bundle(host, version=version).name for host in pkg.HOSTS]
        pipeline.collect(self.incoming, self.dist, version, SHA)
        self.assertEqual({p.name for p in self.dist.iterdir()},
                         {"SHA256SUMS", *names, *(name + ".sha256" for name in names)})
        for row in (self.dist / "SHA256SUMS").read_text().splitlines():
            digest, name = row.split("  ")
            self.assertEqual(digest, pipeline.digest(self.dist / name))

    def test_rc2_exact_asset_names_and_checksums(self):
        version = "v0.7.0-rc.2"
        tagged = "refs/tags/" + version
        self.assertEqual(pipeline.identity("workflow_dispatch", tagged, SHA, version, DRAFT_ID), version)
        with self.assertRaises(ValueError):
            pipeline.identity("workflow_dispatch", "refs/tags/v0.7.0-rc.1", SHA, version, DRAFT_ID)

        archives = {
            "yavo-v0.7.0-rc.2-linux-x64.tar.gz",
            "yavo-v0.7.0-rc.2-macos-arm64.tar.gz",
            "yavo-v0.7.0-rc.2-windows-x64.zip",
        }
        for host in pkg.HOSTS:
            self.bundle(host, version=version)
        pipeline.collect(self.incoming, self.dist, version, SHA)
        checked = archives | {name + ".sha256" for name in archives}
        self.assertEqual({p.name for p in self.dist.iterdir()}, checked | {"SHA256SUMS"})
        self.assertEqual(
            sorted((self.dist / "SHA256SUMS").read_text().splitlines()),
            sorted(pipeline.digest(self.dist / name) + "  " + name for name in checked),
        )
        for name in archives:
            self.assertEqual(
                (self.dist / (name + ".sha256")).read_text(),
                pipeline.digest(self.dist / name) + "  " + name + "\n",
            )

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

    def test_linux_release_requires_all_baseline_compiler_stages(self):
        stages = [dict(label=label, exit_code=0, timed_out=False,
                       argv=["zig", "cc", "-mcpu=baseline"])
                  for label in ("build-s0-from-seed", "build-s1", "build-s2")]
        pkg.require_linux_x64_baseline(stages)
        for bad in (stages[:-1], stages + stages[:1],
                    [dict(stages[0], argv=["zig", "cc"]), *stages[1:]],
                    [dict(stages[0], argv=["zig", "cc", "-mcpu=baseline", "-march=native"]), *stages[1:]]):
            with self.assertRaisesRegex(ValueError, "requires all seed stages"):
                pkg.require_linux_x64_baseline(bad)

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
        self.assertEqual(len(list(self.dist.iterdir())), 7)
        self.assertFalse((self.dist / "smoke.json").exists())

    def test_guide_must_match_source_even_with_valid_checksums(self):
        for host in pkg.HOSTS:
            with self.subTest(host=host):
                bundle = self.bundle(host, guide=b"stale guide")
                with self.assertRaisesRegex(ValueError, "agent guide differs"):
                    pipeline.verify_bundle(bundle.parent, host, TAG, SHA)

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


class FakeDraft:
    def __init__(self):
        self.info = dict(id=123, tag_name=TAG, draft=True, published_at=None, assets=[])
        self.commit = SHA
        self.writes = []

    def __call__(self, url, file=None):
        if file is None:
            if url == f"repos/{REPO}/git/ref/tags/{TAG}":
                return {"object": {"type": "tag", "sha": "b" * 40}}
            if url == f"repos/{REPO}/git/tags/" + "b" * 40:
                return {"object": {"type": "commit", "sha": self.commit}}
            if url == f"repos/{REPO}/releases/{DRAFT_ID}":
                return self.info
            raise AssertionError(url)
        assert url == f"https://uploads.github.com/repos/{REPO}/releases/{DRAFT_ID}/assets?name={file.name}"
        self.writes.append(file.name)
        asset = dict(name=file.name, state="uploaded", digest="sha256:" + pipeline.digest(file))
        self.info["assets"].append(asset)
        return asset


class DraftGate(BundleFixture):
    def setUp(self):
        super().setUp()
        self.packages = {host: self.bundle(host) for host in pkg.HOSTS}
        self.source, self.output = self.incoming, self.dist
        for name in ("install.sh", "install.ps1"):
            (self.root / name).write_bytes((pkg.ROOT / name).read_bytes())
        self.client = FakeDraft()

    def stage(self, client=None):
        draft.stage(self.output, TAG, SHA, REPO, DRAFT_ID, request=client or self.client)

    def test_draft_requires_all_three_real_receipts_before_any_api_write(self):
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/tags/" + TAG,
                                    "GITHUB_SHA": SHA, "GITHUB_REPOSITORY": REPO, "YAVO_RELEASE_TAG": TAG,
                                    "YAVO_DRAFT_ID": DRAFT_ID, "RUNNER_TEMP": str(self.source.parent)}), \
                patch.object(pkg, "source_revision", return_value=SHA), \
                patch.object(pipeline.sys, "argv", ["pipeline", "stage"]), \
                patch.object(pipeline, "ROOT", self.source.parent), patch.object(draft, "stage") as remote:
            for archive in self.packages.values():
                path = archive.parent / "smoke.json"
                prior = path.read_bytes()
                path.write_text(json.dumps(dict(json.loads(prior), hello=False)))
                with self.assertRaisesRegex(ValueError, "receipt"):
                    pipeline.main()
                remote.assert_not_called()
                path.write_bytes(prior)
            with patch("builtins.print"):
                pipeline.main()
            remote.assert_called_once_with(self.source.parent / "build/assets", TAG, SHA, REPO, DRAFT_ID)

    def test_event_sha_cannot_differ_from_checkout(self):
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/tags/" + TAG,
                                    "GITHUB_SHA": SHA, "YAVO_RELEASE_TAG": TAG, "YAVO_DRAFT_ID": DRAFT_ID}), \
                patch.object(pkg, "source_revision", return_value="c" * 40), \
                patch.object(pipeline.sys, "argv", ["pipeline", "stage"]), \
                patch.object(draft, "stage") as remote, self.assertRaisesRegex(ValueError, "checkout differs"):
            pipeline.main()
        remote.assert_not_called()

    def test_no_upload_to_published_mismatched_or_dirty_draft(self):
        pipeline.collect(self.source, self.output, TAG, SHA)
        for change in (dict(draft=False), dict(published_at="today"), dict(id=345), dict(tag_name="v0.1.9"),
                       dict(immutable=True), dict(assets=[dict(name="extra")]),
                       dict(assets=[dict(name="SHA256SUMS", state="uploaded", digest="bad")])):
            client = FakeDraft()
            client.info.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.stage(client)
            self.assertFalse(client.writes)
        self.client.commit = "c" * 40
        with self.assertRaisesRegex(ValueError, "tag moved"):
            self.stage()
        self.assertFalse(self.client.writes)

    def test_partial_upload_rechecks_tag_and_resumes_without_replacing(self):
        pipeline.collect(self.source, self.output, TAG, SHA)

        def move(url, file=None):
            result = self.client(url, file)
            if file:
                self.client.commit = "c" * 40
            return result

        with self.assertRaisesRegex(ValueError, "tag moved"):
            self.stage(move)
        self.assertEqual(len(self.client.writes), 1)
        self.client.commit = SHA
        self.stage()
        self.stage()
        self.assertEqual(sorted(self.client.writes), sorted(p.name for p in self.output.iterdir()))
        self.assertTrue(self.client.info["draft"])

    def test_bad_upload_digest_stops_before_next_file(self):
        pipeline.collect(self.source, self.output, TAG, SHA)

        def invalid(url, file=None):
            result = self.client(url, file)
            return dict(result, digest=None) if file else result

        with self.assertRaisesRegex(ValueError, "upload not verified"):
            self.stage(invalid)
        self.assertEqual(len(self.client.writes), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

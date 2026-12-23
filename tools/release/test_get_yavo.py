#!/usr/bin/env python3
"""Small offline download-boundary tests; optionally install the actual release in an empty home."""
import hashlib
import os
import platform
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "get-yavo.sh"
RELEASE = "v0.7.0-rc.3"
PINS = {
    "linux-x64": "9ba7244b00f5d2be6404c70e3183e66174396d91c8abafedd93301f9a77dd3a5",
    "macos-arm64": "0c4182fac59c83ce7486e651ad765e0a0c3987b8427f6e1e99b8e3da8a4575ae",
}
BASE = "https://github.com/msly/yavo/releases/download/" + RELEASE + "/"


class FetchBoundary(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.home = self.root / "home with spaces"
        self.tmp = self.root / "temp with spaces"
        self.bin = self.root / "commands"
        for path in (self.home, self.tmp, self.bin):
            path.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), TMPDIR=str(self.tmp),
                        PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        FIXTURE=str(self.root), TEST_OS="Linux", TEST_ARCH="x86_64")
        self.env.pop("YAVO_HOME", None)
        self.command("uname", 'case "$1" in -s) echo "$TEST_OS";; -m) echo "$TEST_ARCH";; *) exit 1;; esac')
        # No network: allow downloads only from the real HTTPS origin, to the private stage.
        self.command("curl", """
[ "$1" = -q ] && [ "$2" = --fail ] && [ "$3" = --silent ] && [ "$4" = --show-error ] &&
[ "$5" = --location ] && [ "$6" = --proto ] && [ "$7" = '=https' ] &&
[ "$8" = --proto-redir ] && [ "$9" = '=https' ] || exit 60
shift 9
[ "$1" = --output ] && [ "$#" = 3 ] || exit 61
case "$2" in "$TMPDIR"/get-yavo.*/${3##*/}) ;; *) exit 62 ;; esac
printf '%s\\n' "$3" >> "$FIXTURE/requests"
case "$3" in https://github.com/msly/yavo/releases/download/*) ;; *) exit 63 ;; esac
cat "$FIXTURE/${3##*/}" >"$2"
""")
        self.command("tar", 'touch "$FIXTURE/extracted"; exit 70')

    def command(self, name, body):
        target = self.bin / name
        target.write_text("#!/bin/sh\n" + body + "\n")
        target.chmod(0o755)

    def archive(self, platform="linux-x64"):
        return "yavo-" + RELEASE + "-" + platform + ".tar.gz"

    def sidecar(self, platform="linux-x64", text=None):
        name = self.archive(platform)
        (self.root / (name + ".sha256")).write_text(
            PINS[platform] + "  " + name + "\n" if text is None else text)

    def reject(self, message, requests=(), args=()):
        result = subprocess.run(["sh", str(SCRIPT), *args], env=self.env, cwd=self.root,
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        log = self.root / "requests"
        self.assertEqual(log.read_text().splitlines() if log.exists() else [], [BASE + x for x in requests])
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertFalse((self.root / "extracted").exists())

    def test_unsupported_host_before_download(self):
        for system, arch in [("Linux", "aarch64"), ("Darwin", "x86_64"), ("MINGW64_NT", "x86_64")]:
            with self.subTest(system=system, arch=arch):
                self.env.update(TEST_OS=system, TEST_ARCH=arch)
                self.reject("no shell package")

    def test_bad_argument_is_not_an_alternative_source(self):
        self.reject("usage:", args=("unreviewed-tag",))

    def test_existing_and_dangling_install_not_overwritten(self):
        self.env["YAVO_HOME"] = str(self.home / "custom install")
        installed = Path(self.env["YAVO_HOME"]) / "bin/yavo"
        installed.parent.mkdir(parents=True)
        installed.write_text("existing compiler\n")
        self.reject("refusing to overwrite")
        self.assertEqual(installed.read_text(), "existing compiler\n")
        installed.unlink()
        installed.symlink_to("missing-target")
        self.reject("refusing to overwrite")
        self.assertTrue(installed.is_symlink())

    def test_foreign_path_is_reported_not_executed(self):
        self.command("yavo", 'touch "$FIXTURE/ran-unknown"; exit 7')
        self.reject("could not download release checksum", [self.archive() + ".sha256"])
        self.assertFalse((self.root / "ran-unknown").exists())
        self.assertTrue((self.bin / "yavo").is_file())

    def test_nonempty_directory_and_linked_prefix_stay_untouched(self):
        prefix = self.home / ".yavo"
        prefix.mkdir()
        keep = prefix / ".unrelated"
        keep.write_text("keep")
        self.reject("refusing to overwrite")
        self.assertEqual(keep.read_text(), "keep")
        alias = self.home / "linked prefix"
        alias.symlink_to(prefix, target_is_directory=True)
        self.env["YAVO_HOME"] = str(alias)
        self.reject("refusing to overwrite")
        self.assertTrue(alias.is_symlink())

    def test_relative_prefix_rejected(self):
        self.env["YAVO_HOME"] = "relative"
        self.reject("absolute path")

    def test_missing_checksum(self):
        self.reject("could not download release checksum", [self.archive() + ".sha256"])

    def test_wrong_filename_extra_line_or_unpinned_checksum(self):
        name = self.archive()
        rows = [PINS["linux-x64"] + "  other.tar.gz\n",
                (PINS["linux-x64"] + "  " + name + "\n") * 2, "0" * 64 + "  " + name + "\n"]
        for row in rows:
            with self.subTest(row=row):
                self.sidecar(text=row)
                self.reject("does not match", [name + ".sha256"])
                (self.root / "requests").unlink()

    def test_mac_arm_asset_selection_and_missing_archive(self):
        self.env.update(TEST_OS="Darwin", TEST_ARCH="arm64")
        self.sidecar("macos-arm64")
        name = self.archive("macos-arm64")
        self.reject("could not download native archive", [name + ".sha256", name])

    def test_tampered_archive_is_not_extracted(self):
        name = self.archive()
        self.sidecar()
        (self.root / name).write_bytes(b"wrong archive")
        self.reject("SHA-256 mismatch", [name + ".sha256", name])


@unittest.skipUnless(os.environ.get("YAVO_TEST_LIVE_BOOTSTRAP") == "1",
                     "set YAVO_TEST_LIVE_BOOTSTRAP=1 for a real install and hello")
class LiveBootstrap(unittest.TestCase):
    def test_clean_install_hello_and_idempotence(self):
        with tempfile.TemporaryDirectory() as root:
            work = Path(root)
            home = work / "isolated home"
            tmp = work / "temp with spaces"
            home.mkdir()
            tmp.mkdir()
            env = dict(os.environ, HOME=str(home), TMPDIR=str(tmp))
            for key in ("YAVO_HOME", "YAVO_ZIG_ARCHIVE", "ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR",
                        "XDG_CACHE_HOME"):
                env.pop(key, None)
            profile = home / ".profile"
            profile.write_text("# keep profile unchanged\n")
            subprocess.run(["sh"], input=SCRIPT.read_bytes(), env=env, cwd=work, check=True, timeout=600)
            exe = home / ".yavo/bin/yavo"
            before = exe.read_bytes()
            (work / "hello.yv").write_text('fn main() { println("Hello, Yavo!") }\n')
            subprocess.run([exe, "toolchain", "status"], env=env, cwd=work, check=True, timeout=60)
            actual = subprocess.check_output([exe, "run", "hello.yv"], env=env, cwd=work, timeout=180)
            self.assertEqual(actual, b"Hello, Yavo!\n")
            repeat = subprocess.run(["sh", str(SCRIPT)], env=env, cwd=work, capture_output=True, timeout=10)
            self.assertEqual(repeat.returncode, 0, repeat.stderr)
            self.assertIn(b"Already installed", repeat.stdout)
            self.assertEqual(exe.read_bytes(), before)
            self.assertEqual(profile.read_text(), "# keep profile unchanged\n")
            self.assertFalse(list(tmp.glob("get-yavo.*")))


    def test_genuine_rc2_upgrade_rollback_and_failed_download(self):
        # Verified detached archive hashes from the public RC2 release, not mocks.
        machine = (platform.system(), platform.machine())
        old_host, old_sha = {
            ("Linux", "x86_64"): ("linux-x64", "bd418c3d8cfdb057ddf71da787450743d1d232b644eca916281a723479cba086"),
            ("Darwin", "arm64"): ("macos-arm64", "575b01a1d785c8ca6dc13b568d8a3ebc1bcbed49918cd569d9e963dcd59ac0dd"),
        }[machine]
        old_tag = "v0.7.0-rc.2"
        stem = f"yavo-{old_tag}-{old_host}"
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            home = work / "user's home"
            tmp = work / "tmp"
            home.mkdir()
            tmp.mkdir()
            env = dict(os.environ, HOME=str(home), TMPDIR=str(tmp))
            for key in ("YAVO_HOME", "YAVO_ZIG_ARCHIVE", "ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR",
                        "XDG_CACHE_HOME"):
                env.pop(key, None)
            bundle = work / (stem + ".tar.gz")
            url = f"https://github.com/msly/yavo/releases/download/{old_tag}/{bundle.name}"
            subprocess.run(["curl", "-qfsSL", "--proto", "=https", "--proto-redir", "=https",
                            "-o", bundle, url], check=True, timeout=120)
            self.assertEqual(hashlib.sha256(bundle.read_bytes()).hexdigest(), old_sha)
            subprocess.run(["tar", "-xzf", bundle, "-C", work], check=True)
            subprocess.run(["sh", str(work / stem / "install.sh")], env=env, cwd=work, check=True, timeout=600)
            old = home / ".yavo/bin/yavo"
            before = old.read_bytes()
            env["PATH"] = str(old.parent) + os.pathsep + env["PATH"]
            new = home / (".yavo-" + RELEASE)
            fixture = work / "hello.yv"
            fixture.write_text('fn main() { println("Hello, Yavo!") }\n')
            fail = work / "fail-curl"
            fail.mkdir()
            bad = fail / "curl"
            bad.write_text("#!/bin/sh\nexit 22\n")
            bad.chmod(0o755)
            no_network = dict(env, PATH=str(fail) + os.pathsep + env["PATH"])
            def run_boot(e):
                return subprocess.run(["sh"], input=SCRIPT.read_bytes(), env=e, cwd=work,
                                      capture_output=True, timeout=600)
            denied = run_boot(no_network)
            self.assertNotEqual(denied.returncode, 0)
            self.assertIn(b"could not download release checksum", denied.stderr)
            self.assertFalse(new.exists())
            self.assertEqual(old.read_bytes(), before)
            installed = run_boot(env)
            self.assertEqual(installed.returncode, 0, installed.stderr)
            self.assertIn(b"Keeping v0.7.0-rc.2", installed.stderr)
            # Execute the exact printed selection lines in a child shell, including quote escaping.
            selected = b"\n".join(line.strip() for line in installed.stdout.splitlines()
                                   if line.startswith(b"  ")).decode()
            self.assertIn("export YAVO_HOME=", selected)
            selected_out = subprocess.check_output(["sh", "-ec", selected + '\nyavo run hello.yv'],
                                                   cwd=work, env=env, timeout=180)
            self.assertEqual(selected_out.decode().splitlines(), [str(new / "bin/yavo"), "Hello, Yavo!"])
            old_out = subprocess.check_output(["sh", "-ec", "command -v yavo; yavo run hello.yv"],
                                              env=env, cwd=work, timeout=180)
            self.assertEqual(old_out.decode().splitlines(), [str(old), "Hello, Yavo!"])
            self.assertEqual(old.read_bytes(), before)
            no_op = run_boot(no_network)
            self.assertEqual(no_op.returncode, 0, no_op.stderr)
            self.assertIn(b"Already installed", no_op.stdout)


if __name__ == "__main__":
    unittest.main()

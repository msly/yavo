#!/usr/bin/env python3
"""Offline HTTPS/release/activation boundary controls; optional real native package smoke."""
import hashlib
import io
import json
import os
import platform
import shutil
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "get-yavo.sh"
API = "https://api.github.com/repos/msly/yavo/releases"
BASE = "https://github.com/msly/yavo/releases/download/"
RC3 = "v0.7.0-rc.3"
RC2 = "v0.7.0-rc.2"
STABLE = "v0.8.0"
PRE = "v0.9.0-rc.1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


class FetchBoundary(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.home = self.root / "user's home with spaces"
        self.tmp = self.root / "temp with spaces"
        self.bin = self.root / "commands"
        self.fixture = self.root / "server"
        for path in (self.home, self.tmp, self.bin, self.fixture):
            path.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), TMPDIR=str(self.tmp),
                        PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        FIXTURE=str(self.fixture), TEST_OS="Linux", TEST_ARCH="x86_64")
        self.env.pop("YAVO_HOME", None)
        self.command("uname", 'case "$1" in -s) echo "$TEST_OS";; -m) echo "$TEST_ARCH";; *) exit 1;; esac')
        # No network: check the actual curl arguments and destination boundary.
        curl = self.bin / "curl"
        curl.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
from urllib.parse import urlsplit
a = sys.argv[1:]
assert a[0] == '-q' and a[a.index('--proto')+1] == '=https' and a[a.index('--proto-redir')+1] == '=https'
assert '--location' in a and '--silent' in a and '--show-error' in a
url = a[-1]; target = pathlib.Path(a[a.index('--output')+1])
assert target.parent.parent == pathlib.Path(os.environ['TMPDIR']) and target.parent.name.startswith('get-yavo.')
root = pathlib.Path(os.environ['FIXTURE'])
with (root/'requests').open('a') as f: f.write(url+'\\n')
u = urlsplit(url)
if u.netloc == 'api.github.com':
    assert '--write-out' in a and u.path.startswith('/repos/msly/yavo/releases')
    rows = json.loads((root/'releases.json').read_text()) if (root/'releases.json').exists() else []
    if u.path.endswith('/latest'): rows = next((r for r in rows if not r['prerelease'] and not r['draft']), None)
    elif '/tags/' in u.path: rows = next((r for r in rows if r['tag_name']==u.path.rsplit('/',1)[1]), None)
    else: assert u.query == 'per_page=100&page=1'
    target.write_text(json.dumps(rows)); sys.stdout.write('404' if rows is None else '200')
elif u.netloc == 'github.com':
    assert '--fail' in a and u.path.startswith('/msly/yavo/releases/download/')
    f = root / u.path.rsplit('/', 1)[1]
    if not f.is_file(): sys.exit(22)
    target.write_bytes(f.read_bytes())
else: sys.exit(63)
""")
        curl.chmod(0o755)
        self.profile = self.home / ".profile"
        self.profile.write_text("leave my shell unchanged\n")
        self.rows = []

    def command(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def release(self, tag, host="linux-x64", zigver="0.17.1", install_fail=False, member_link=False):
        native_host = {"linux-x64": "x86_64-linux", "macos-arm64": "aarch64-macos"}[host]
        fake_zig = b"#!/bin/sh\necho mock-zig\n"
        zig_digest = sha(fake_zig)
        version = (f"format=yavo-native-1\nversion={tag}\nhost={native_host}\n"
                   f"commit={'a'*40}\nzig_version={zigver}\nzig_binary_sha256={zig_digest}\n").encode()
        compiler = (f'#!/bin/sh\ncase "$1" in --version) echo "{tag}";; check) :;; '
                    'toolchain) echo "$YAVO_HOME";; run) echo "Hello, Yavo!";; *) exit 88;; esac\n').encode()
        installer = ("#!/bin/sh\nset -eu\ncd \"$(dirname \"$0\")\"\n"
                     f'tool="$YAVO_HOME/toolchains/zig-{native_host}-{zigver}"\n'
                     'mkdir -p "$YAVO_HOME/bin" "$tool/lib"\n'
                     'cp yavo "$YAVO_HOME/bin/yavo"\n'
                     'if [ ! -e "$tool/zig" ]; then printf "#!/bin/sh\\necho mock-zig\\n" > "$tool/zig"; chmod +x "$tool/zig"; fi\n'
                     + ("exit 7\n" if install_fail else "")).encode()
        files = dict(VERSION=version, yavo=compiler, **{"install.sh": installer, "AGENTS.md": b"guide",
                     "hello.yv": b"example", "toolchain.lock": b"lock", "LICENSE": b"license"})
        files["SHA256SUMS"] = "".join(f"{sha(data)}  {name}\n" for name, data in sorted(files.items())).encode()
        stem = f"yavo-{tag}-{host}"
        archive = self.fixture / (stem + ".tar.gz")
        with tarfile.open(archive, "w:gz") as tar:
            for name, data in files.items():
                meta = tarfile.TarInfo(stem + "/" + name)
                if member_link and name == "LICENSE":
                    meta.type = tarfile.SYMTYPE
                    meta.linkname = "../../escaped"
                    tar.addfile(meta)
                    continue
                meta.size = len(data)
                meta.mode = 0o755 if name in ("yavo", "install.sh") else 0o644
                tar.addfile(meta, io.BytesIO(data))
        detached = archive.with_name(archive.name + ".sha256")
        detached.write_text(f"{sha(archive.read_bytes())}  {archive.name}\n")
        row = dict(tag_name=tag, prerelease="-" in tag, draft=False,
                   published_at=f"2026-12-{len(self.rows)+1:02d}T00:00:00Z", id=len(self.rows)+1,
                   assets=[dict(name=f.name, state="uploaded", size=f.stat().st_size,
                                browser_download_url=BASE + tag + "/" + f.name,
                                digest="sha256:"+sha(f.read_bytes())) for f in (archive, detached)])
        self.rows.insert(0, row)
        self.sync()
        return archive, detached

    def sync(self):
        (self.fixture / "releases.json").write_text(json.dumps(self.rows))

    def requests(self):
        f = self.fixture / "requests"
        return f.read_text().splitlines() if f.exists() else []

    def reset_requests(self):
        f = self.fixture / "requests"
        if f.exists():
            f.unlink()

    @property
    def prefix(self):
        return Path(self.env.get("YAVO_HOME", self.home / ".yavo"))

    @property
    def active(self):
        return self.prefix / "bin/yavo"

    def run_boot(self, *args):
        # Same stdin execution as the documented curl pipeline.
        result = subprocess.run(["sh", "-s", "--", *args], input=SCRIPT.read_bytes(), env=self.env,
                                cwd=self.root, capture_output=True, timeout=30)
        self.assertEqual(self.profile.read_text(), "leave my shell unchanged\n")
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertFalse((self.prefix / ".install-lock").exists() and "stale" not in result.stderr.decode())
        for pattern in (".get-yavo-stage.*", "bin/.get-yavo-activate.*",
                        "toolchains/.get-yavo-tool.*", ".get-yavo/releases/.stage.*"):
            self.assertFalse(list(self.prefix.glob(pattern)), pattern)
        return result

    def accept(self, *args):
        result = self.run_boot(*args)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result

    def reject(self, message, *args):
        result = self.run_boot(*args)
        self.assertNotEqual(result.returncode, 0, result.stdout.decode())
        self.assertIn(message, result.stderr.decode())
        return result

    def active_version(self):
        return subprocess.check_output([self.active, "--version"], env=self.env, text=True).strip()

    def test_unsupported_host_before_download(self):
        for system, arch in [("Linux", "aarch64"), ("Darwin", "x86_64"), ("MINGW64_NT", "x86_64")]:
            with self.subTest(system=system, arch=arch):
                self.env.update(TEST_OS=system, TEST_ARCH=arch)
                self.reject("no shell package")
        self.assertEqual(self.requests(), [])

    def test_bad_arguments_and_relative_prefix(self):
        self.reject("invalid arguments", "unreviewed-tag")
        self.reject("invalid release version", "--version", "../../escape")
        self.env["YAVO_HOME"] = "relative"
        self.reject("absolute path")
        self.assertEqual(self.requests(), [])

    def test_no_jq_fails_before_network(self):
        for name in ("sh", "sha256sum" if shutil.which("sha256sum") else "shasum"):
            (self.bin / name).symlink_to(shutil.which(name))
        self.env["PATH"] = str(self.bin)
        self.reject("need jq")
        self.assertEqual(self.requests(), [])
        self.assertFalse(self.prefix.exists())

    def test_missing_stable_no_rc_fallback_and_no_prefix_created(self):
        self.release(PRE)
        self.reject("no published stable release")
        self.assertFalse(self.prefix.exists())
        self.assertEqual(self.requests(), [API+"/latest"])

    def test_prerelease_only_by_opt_in(self):
        self.release(PRE)
        self.accept("--prerelease")
        self.assertEqual(self.active_version(), PRE)

    def test_stable_ignores_published_prerelease(self):
        self.release(STABLE)
        self.release(PRE)
        self.accept()
        self.assertEqual(self.active_version(), STABLE)
        self.assertNotIn(BASE+PRE+"/", "\n".join(self.requests()))

    def test_mac_arm_asset_selection(self):
        self.env.update(TEST_OS="Darwin", TEST_ARCH="arm64")
        self.release(STABLE, host="macos-arm64")
        self.accept()
        self.assertEqual(self.active_version(), STABLE)
        self.assertTrue(any("macos-arm64.tar.gz" in x for x in self.requests()))

    def test_upgrade_same_path_rollback_and_noop(self):
        self.release(STABLE)
        self.accept()
        old = self.active.read_bytes()
        self.env["YAVO_HOME"] = str(self.prefix)
        self.env["PATH"] = str(self.active.parent) + os.pathsep + self.env["PATH"]
        (self.prefix / "user-note").write_text("keep")
        self.release("v0.8.1", zigver="0.18.0")
        self.accept()
        self.assertEqual(self.active_version(), "v0.8.1")
        self.assertEqual(subprocess.check_output(["yavo", "run", "hello"], env=self.env), b"Hello, Yavo!\n")
        self.assertEqual((self.prefix/".get-yavo/releases"/STABLE/"yavo").read_bytes(), old)
        self.assertEqual((self.prefix/"user-note").read_text(), "keep")
        self.assertTrue((self.prefix/"toolchains/zig-x86_64-linux-0.17.1/zig").is_file())
        self.assertTrue((self.prefix/"toolchains/zig-x86_64-linux-0.18.0/zig").is_file())
        self.reset_requests()
        self.assertIn(b"Already installed", self.accept().stdout)
        self.assertEqual(self.requests(), [API+"/latest"])
        self.reset_requests()
        self.accept("--rollback", STABLE)
        self.assertEqual(self.active_version(), STABLE)
        self.assertEqual(self.active.read_bytes(), old)
        self.assertEqual(self.requests(), [])
        self.accept("--rollback", "v0.8.1")
        self.assertEqual(self.active_version(), "v0.8.1")

    def test_reject_downgrade_across_channels(self):
        self.release(PRE)
        self.accept("--prerelease")
        self.release(STABLE)
        self.reject("refusing to downgrade")
        self.assertEqual(self.active_version(), PRE)

    def test_same_tag_republished_refused(self):
        self.release(STABLE)
        self.accept()
        self.release(STABLE, zigver="0.18.0")
        self.reject("different archive bytes")
        self.assertEqual(self.active_version(), STABLE)

    def test_existing_and_dangling_install_not_overwritten(self):
        self.env["YAVO_HOME"] = str(self.home / "custom install")
        self.active.parent.mkdir(parents=True)
        self.active.write_text("existing compiler\n")
        self.active.chmod(0o755)
        self.reject("refusing to overwrite")
        self.assertEqual(self.active.read_text(), "existing compiler\n")
        self.active.unlink()
        self.active.symlink_to("missing-target")
        self.reject("refusing to overwrite")
        self.assertTrue(self.active.is_symlink())
        self.assertEqual(self.requests(), [])

    def test_foreign_path_not_executed(self):
        self.command("yavo", 'touch "$FIXTURE/ran-unknown"; exit 7')
        self.release(STABLE)
        self.accept()
        self.assertFalse((self.fixture / "ran-unknown").exists())

    def test_nonempty_and_linked_prefix_preserved(self):
        self.prefix.mkdir()
        keep = self.prefix / ".unrelated"
        keep.write_text("keep")
        self.reject("refusing to overwrite")
        alias = self.home / "linked prefix"
        alias.symlink_to(self.prefix, target_is_directory=True)
        self.env["YAVO_HOME"] = str(alias)
        self.reject("refusing to overwrite")
        self.assertEqual(keep.read_text(), "keep")
        self.assertTrue(alias.is_symlink())
        self.assertEqual(self.requests(), [])

    def test_stale_lock_refused(self):
        lock = self.prefix / ".install-lock"
        lock.mkdir(parents=True)
        self.reject("stale .install-lock")
        self.assertTrue(lock.is_dir())
        self.assertEqual(self.requests(), [])

    def test_missing_checksum_or_asset(self):
        archive, detached = self.release(STABLE)
        detached.unlink()
        self.reject("could not download release checksum")
        self.release(STABLE)
        archive.unlink()
        self.reject("could not download native archive")
        self.assertFalse(self.active.exists())

    def test_checksum_name_extra_line_and_api_digest_mismatch(self):
        for mode in ("name", "extra", "digest"):
            with self.subTest(mode=mode):
                archive, detached = self.release(STABLE)
                good = detached.read_text()
                detached.write_text(good.replace(archive.name, "other.tar.gz") if mode == "name" else good * 2)
                if mode != "digest":
                    self.rows[0]["assets"][1]["digest"] = "sha256:"+sha(detached.read_bytes())
                    self.sync()
                self.reject("release checksum file does not match")
        self.assertFalse(self.active.exists())

    def test_tampered_archive_and_nonregular_member(self):
        archive, _ = self.release(STABLE)
        archive.write_bytes(b"wrong archive")
        self.reject("native archive SHA-256 mismatch")
        self.release(STABLE, member_link=True)
        self.reject("non-regular archive member")
        self.assertFalse(self.active.exists())
        self.assertFalse((self.root / "escaped").exists())

    def test_release_requires_api_asset_digest(self):
        self.release(STABLE)
        self.rows[0]["assets"][0]["digest"] = None
        self.sync()
        self.reject("missing verified native archive")
        self.assertEqual(self.requests(), [API+"/latest"])

    def test_historical_rc3_pin_preserved(self):
        self.release(RC3)
        self.reject("historical release archive digest changed", "--version", RC3)
        self.assertEqual(self.requests(), [API+"/tags/"+RC3])

    def test_failed_stage_does_not_switch(self):
        self.release(STABLE)
        self.accept()
        before = (os.readlink(self.active), self.active.read_bytes())
        self.release("v0.8.1", install_fail=True)
        self.reject("bundled installer failed")
        self.assertEqual((os.readlink(self.active), self.active.read_bytes()), before)
        self.assertFalse((self.prefix/".get-yavo/releases/v0.8.1").exists())
        self.assertFalse(list(self.prefix.glob(".get-yavo-stage.*")))

    def test_modified_retained_package_refused(self):
        self.release(STABLE)
        self.accept()
        guide = self.prefix/".get-yavo/releases"/STABLE/"AGENTS.md"
        guide.write_text("user modified documentation")
        self.release("v0.8.1")
        self.reject("refusing to overwrite")
        self.assertEqual(guide.read_text(), "user modified documentation")

    def test_conflicting_new_toolchain_preserved(self):
        self.release(STABLE)
        self.accept()
        other = self.prefix/"toolchains/zig-x86_64-linux-0.18.0/zig"
        other.parent.mkdir()
        other.write_text("unknown")
        self.release("v0.8.1", zigver="0.18.0")
        self.reject("existing Zig at this version differs")
        self.assertEqual(other.read_text(), "unknown")
        self.assertEqual(self.active_version(), STABLE)

    def test_contending_updates_cannot_corrupt_activation(self):
        self.release(STABLE)
        workers = [subprocess.Popen(["sh", str(SCRIPT)], env=self.env, cwd=self.root,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
        outcomes = [p.communicate(timeout=30) for p in workers]
        self.assertTrue(any(p.returncode == 0 for p in workers), outcomes)
        self.assertEqual(self.active_version(), STABLE)
        self.assertFalse((self.prefix/".install-lock").exists())
        self.assertFalse(list(self.prefix.glob(".get-yavo-stage.*")))
        self.accept()


@unittest.skipUnless(os.environ.get("YAVO_TEST_LIVE_BOOTSTRAP") == "1",
                     "set YAVO_TEST_LIVE_BOOTSTRAP=1 for real RC2 → RC3 upgrade, rollback and Hello")
class LiveBootstrap(unittest.TestCase):
    def test_genuine_rc2_upgrade_rollback_and_failed_discovery(self):
        machine = (platform.system(), platform.machine())
        host, old_sha = {
            ("Linux", "x86_64"): ("linux-x64", "bd418c3d8cfdb057ddf71da787450743d1d232b644eca916281a723479cba086"),
            ("Darwin", "arm64"): ("macos-arm64", "575b01a1d785c8ca6dc13b568d8a3ebc1bcbed49918cd569d9e963dcd59ac0dd"),
        }[machine]
        stem = f"yavo-{RC2}-{host}"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            home = root / "user's home"
            tmp = root / "tmp"
            home.mkdir()
            tmp.mkdir()
            env = dict(os.environ, HOME=str(home), TMPDIR=str(tmp))
            for key in ("YAVO_HOME", "YAVO_CACHE_DIR", "YAVO_CC", "ZIG_GLOBAL_CACHE_DIR",
                        "ZIG_LOCAL_CACHE_DIR", "XDG_CACHE_HOME"):
                env.pop(key, None)
            profile = home/".profile"
            profile.write_text("keep\n")
            bundle = Path(os.environ.get("YAVO_TEST_OLD_ARCHIVE", root/(stem+".tar.gz")))
            if not bundle.exists():
                subprocess.run(["curl", "-qfsSL", "--proto", "=https", "--proto-redir", "=https", "-o", bundle,
                                BASE+RC2+"/"+bundle.name], check=True, timeout=120)
            self.assertEqual(sha(bundle.read_bytes()), old_sha)
            subprocess.run(["tar", "-xzf", bundle, "-C", root], check=True)
            subprocess.run(["sh", str(root/stem/"install.sh")], env=env, cwd=root, check=True, timeout=600)
            prefix = home/".yavo"
            exe = prefix/"bin/yavo"
            before = exe.read_bytes()
            env["YAVO_HOME"] = str(prefix)
            env["PATH"] = str(exe.parent) + os.pathsep + env["PATH"]
            (root/"hello.yv").write_text('fn main() { println("Hello, Yavo!") }\n')
            fail = root/"fail-curl"
            fail.mkdir()
            bad = fail/"curl"
            bad.write_text("#!/bin/sh\nexit 22\n")
            bad.chmod(0o755)
            offline = dict(env, PATH=str(fail)+os.pathsep+env["PATH"])

            # Snapshot the exact reviewed script once; no concurrent editing
            # can alter any later pipeline or its rollback branch.
            script_bytes = SCRIPT.read_bytes()
            script_copy = root / "reviewed-get-yavo.sh"
            script_copy.write_bytes(script_bytes)
            def boot(e, *args):
                return subprocess.run(["sh", "-s", "--", *args], input=script_bytes, env=e, cwd=root,
                                      capture_output=True, timeout=600)
            denied = boot(offline, "--version", RC3)
            self.assertNotEqual(denied.returncode, 0)
            self.assertEqual(exe.read_bytes(), before)
            self.assertFalse(exe.is_symlink())

            # Verify actual check/status/build/run from one persistent caller
            # shell: the command remains hashed on the same original PATH.
            env["SCRIPT_UNDER_TEST"] = str(script_copy)
            env["OLD_TAG"] = RC2
            env["NEW_TAG"] = RC3
            (root/"old-bytes").write_bytes(before)
            # The current live prerelease can also be exercised explicitly,
            # while the default regression remains fixed to RC3.
            use_channel = os.environ.get("YAVO_TEST_LIVE_PRERELEASE") == "1"
            env["LIVE_CHANNEL"] = "--prerelease" if use_channel else "--version"
            commands = """
set -eu
verify() {
    [ "$(command -v yavo)" = "$YAVO_HOME/bin/yavo" ]
    yavo check hello.yv
    yavo toolchain status
    [ "$(yavo run hello.yv)" = "Hello, Yavo!" ]
    printf 'same PATH compiler check/status/Hello passed\n'
}
verify
if [ "$LIVE_CHANNEL" = "--prerelease" ]; then
    sh -s -- --prerelease < "$SCRIPT_UNDER_TEST"
else
    sh -s -- --version "$NEW_TAG" < "$SCRIPT_UNDER_TEST"
fi
[ "$(readlink "$YAVO_HOME/bin/yavo")" = "../.get-yavo/releases/$NEW_TAG/yavo" ]
cmp "$YAVO_HOME/.get-yavo/releases/$OLD_TAG/yavo" old-bytes
grep -Fx "version=$NEW_TAG" "$YAVO_HOME/.get-yavo/releases/$NEW_TAG/VERSION"
verify
sh -s -- --version "$NEW_TAG" < "$SCRIPT_UNDER_TEST"
sh -s -- --rollback "$OLD_TAG" < "$SCRIPT_UNDER_TEST"
cmp "$YAVO_HOME/bin/yavo" old-bytes
verify
"""
            subprocess.run(["sh", "-ec", commands], cwd=root, env=env, check=True, timeout=900)
            self.assertTrue(exe.is_symlink())
            self.assertEqual(exe.read_bytes(), before)
            self.assertIn(f"version={RC3}", (prefix/".get-yavo/releases"/RC3/"VERSION").read_text())
            rollback = boot(offline, "--rollback", RC3)
            self.assertEqual(rollback.returncode, 0, rollback.stderr.decode())
            self.assertNotEqual(exe.read_bytes(), before)
            self.assertEqual(profile.read_text(), "keep\n")
            self.assertFalse(list(tmp.glob("get-yavo.*")))


if __name__ == "__main__":
    unittest.main()

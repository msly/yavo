"""Build native snapshots or a three-host, exact-tag candidate. No publish operation."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile

import draft
import package as pkg

ROOT, RELEASE = pkg.ROOT, Path(__file__).resolve().parent
require, digest = pkg.require, pkg.seed.sha256_file


def identity(event, ref, sha, tag, draft_id=""):
    require(re.fullmatch("[0-9a-f]{40}", sha), "expected full source SHA")
    if event == "workflow_dispatch" and (tag or draft_id):
        require(pkg.VERSION.fullmatch(tag) and ref == "refs/tags/" + tag
                and re.fullmatch("[1-9][0-9]*", draft_id), "expected matching tag and draft ID")
        return tag
    require(not tag and not draft_id and (event == "workflow_dispatch" or
            (event == "push" and ref == "refs/heads/release/native-bundles")), "not a snapshot trigger")
    return "snapshot-" + sha[:12]


def asset_name(host, version):
    return "yavo-" + version + "-" + pkg.HOSTS[host] + (".zip" if host == "x86_64-windows" else ".tar.gz")


def verify_bundle(folder, host, version, sha):
    name = asset_name(host, version)
    archive = folder / name
    checksum = folder / (name + ".sha256")
    require(checksum.read_text(encoding="ascii") == digest(archive) + "  " + name + "\n", "archive hash mismatch")
    windows = host == "x86_64-windows"
    stem = name.removesuffix(".zip" if windows else ".tar.gz")
    script = "install.ps1" if windows else "install.sh"
    files = {stem + "/" + f for f in ("VERSION", "LICENSE", "toolchain.lock", "SHA256SUMS", "hello.yv",
                                      script, "AGENTS.md", "yavo.exe" if windows else "yavo")}
    if windows:
        with zipfile.ZipFile(archive) as bundle:
            require(len(bundle.namelist()) == len(files) and set(bundle.namelist()) == files, "unexpected ZIP")
            data = {path.split("/")[1]: bundle.read(path) for path in files}
    else:
        with tarfile.open(archive, "r:gz") as bundle:
            require(len(bundle.getnames()) == len(files) and set(bundle.getnames()) == files
                    and all(e.isfile() for e in bundle.getmembers()), "unexpected tar")
            data = {path.split("/")[1]: bundle.extractfile(path).read() for path in files}
    sums = data.pop("SHA256SUMS")
    require(sums == "".join(f"{pkg.seed.sha256_bytes(raw)}  {key}\n"
                            for key, raw in sorted(data.items())).encode(), "internal checksums differ")
    rows = data["VERSION"].decode("ascii").splitlines()
    meta = dict(row.split("=", 1) for row in rows)
    require(len(rows) == len(meta) and meta["format"] == "yavo-native-1" and meta["version"] == version
            and meta["host"] == host and meta["commit"] == sha, "tag, host or source SHA mismatch")
    require(data[script] == (ROOT / script).read_bytes() and data["toolchain.lock"] == pkg.seed.LOCK.read_bytes()
            and data["hello.yv"] == (RELEASE / "hello.yv").read_bytes()
            and data["AGENTS.md"] == pkg.GUIDE.read_bytes(), "installer, Zig lock, example or agent guide differs")
    return {"version": version, "host": host, "commit": sha, "asset": name, "sha256": digest(archive)}


def check_bundled_guide(archive, host, work):
    # verify_bundle already checked the exact member set and exact guide bytes.
    windows = host == "x86_64-windows"
    exe = "yavo.exe" if windows else "yavo"
    stem = archive.name.removesuffix(".zip" if windows else ".tar.gz")
    with (zipfile.ZipFile(archive) if windows else tarfile.open(archive, "r:gz")) as bundle:
        read = bundle.read if windows else lambda name: bundle.extractfile(name).read()
        guide = read(f"{stem}/AGENTS.md")
        compiler = work / exe
        compiler.write_bytes(read(f"{stem}/{exe}"))
    compiler.chmod(0o700)
    help_run = subprocess.run([compiler, "--help"], cwd=work, capture_output=True, check=True, timeout=15)
    usage = subprocess.run([compiler], cwd=work, capture_output=True, timeout=15)
    require(help_run.stdout.startswith(b"yavo - ") and not help_run.stderr
            and usage.returncode == 2 and not usage.stdout
            and usage.stderr.startswith(b"usage: yavo check ")
            and b"yavo-selfhost" not in help_run.stdout + usage.stderr, "wrong public help command name")
    library = ROOT / "tools/ci"
    sys.path.insert(0, str(library))
    try:
        import agent_docs
        report = agent_docs.check_guide(compiler, work / "guide", guide,
                                       (library / "agent-doc-cases.json").read_bytes())
    finally:
        sys.path.pop(0)
    require(report["status"] == "passed", "bundled language reference examples failed")


def native(host, version, tag, sha):
    require(pkg.seed.host_key() == host, "wrong native runner")
    output = ROOT / "build/release"
    subprocess.run([sys.executable, "-B", RELEASE / "package.py", "--output", output,
                    *(["--tag", tag] if tag else [])], check=True, cwd=ROOT)
    record = verify_bundle(output, host, version, sha)
    env = dict(os.environ)
    for key in ("YAVO_INSTALL_ONLY", "YAVO_TEST_ZIG_ROOT", "YAVO_ZIG_ARCHIVE", "YAVO_HOME"):
        env.pop(key, None)
    script = ["pwsh", "-NoProfile", "-File", RELEASE / "smoke.ps1"] if os.name == "nt" else ["sh", RELEASE / "smoke.sh"]
    with tempfile.TemporaryDirectory() as cwd:
        result = subprocess.run([*script, output / record["asset"]], env=env, cwd=cwd,
                                stdout=subprocess.PIPE, check=True, timeout=1200)
    require(result.stdout.splitlines()[-1:] == [b"Hello, Yavo!"], "native run evidence missing")
    with tempfile.TemporaryDirectory() as cwd:
        check_bundled_guide(output / record["asset"], host, Path(cwd))
    require(record == verify_bundle(output, host, version, sha), "bundle changed during smoke test")
    (output / "smoke.json").write_text(json.dumps(dict(record, hello=True)), encoding="utf-8")
    print("Installed and ran Hello, Yavo!", record)


def collect(source, output, version, sha, *, snapshot=False):
    import shutil
    if snapshot:
        require(version == "snapshot-" + sha[:12], "invalid snapshot")
    else:
        require(pkg.VERSION.fullmatch(version), "snapshots and trials cannot be staged")
    require({folder.name for folder in source.iterdir()} == {f"native-{sha}-{h}" for h in pkg.HOSTS},
            "requires three native artifacts from this commit")
    assets = []
    for host in pkg.HOSTS:
        folder = source / f"native-{sha}-{host}"
        record = verify_bundle(folder, host, version, sha)
        smoke = json.loads((folder / "smoke.json").read_bytes())
        require(smoke.get("hello") is True and smoke == dict(record, hello=True), "native smoke receipt mismatch")
        assets.extend([folder / record["asset"], folder / (record["asset"] + ".sha256")])
    output.mkdir(parents=True)
    for path in assets:
        shutil.copyfile(path, output / path.name)
    (output / "SHA256SUMS").write_bytes("".join(f"{digest(path)}  {path.name}\n" for path in assets).encode())


def main():
    event, ref, sha = (os.environ["GITHUB_" + name] for name in ("EVENT_NAME", "REF", "SHA"))
    tag = os.environ.get("YAVO_RELEASE_TAG", "")
    draft_id = os.environ.get("YAVO_DRAFT_ID", "")
    version = identity(event, ref, sha, tag, draft_id)
    require(pkg.source_revision(tag) == sha, "checkout differs from event SHA")
    if sys.argv[1:] == ["native"]:
        native(os.environ["NATIVE_HOST"], version, tag, sha)
        return
    require(sys.argv[1:] == (["stage"] if tag else ["snapshot"]), "wrong assembly mode")
    output = ROOT / "build" / "assets"
    collect(Path(os.environ["RUNNER_TEMP"]) / "incoming", output, version, sha, snapshot=not tag)
    if tag:
        draft.stage(output, tag, sha, os.environ["GITHUB_REPOSITORY"], draft_id)
        print(f"Verified 7 assets on draft {draft_id}; publication is manual.")


if __name__ == "__main__":
    main()

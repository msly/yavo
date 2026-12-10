#!/usr/bin/env python3
"""Verify or reproduce the exact archived Rust reference; never use it implicitly."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tools/ci/rust-archive.json"
COMMIT = "82ed3252026e240abb584697727308b5bb95c954"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive_bytes(manifest, read):
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
            for row in manifest["files"]:
                data = read(row["path"])
                if len(data) != row["bytes"] or sha(data) != row["sha256"]:
                    raise ValueError("archived source differs: " + row["path"])
                info = tarfile.TarInfo("rust-stage0-final/" + row["path"])
                info.size, info.mode = len(data), 0o644
                archive.addfile(info, io.BytesIO(data))
    result = raw.getvalue()
    if len(result) != manifest["archive"]["bytes"] or sha(result) != manifest["archive"]["sha256"]:
        raise ValueError("reconstructed Rust archive differs from the committed identity")
    return result


def verify(historical, output, archive=None):
    manifest = json.loads(MANIFEST.read_bytes())
    if manifest["commit"] != COMMIT:
        raise ValueError("historical reference commit changed")
    historical = historical.resolve() if historical else None
    if historical is not None:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=historical, text=True).strip()
        if head != COMMIT or subprocess.check_output(["git", "diff", "--name-only", "HEAD"], cwd=historical):
            raise ValueError("historical reference must be the unmodified pinned checkout")
        read = lambda path: (historical / path).read_bytes()
    else:
        read = lambda path: subprocess.check_output(["git", "show", COMMIT + ":" + path], cwd=ROOT)
    data = archive_bytes(manifest, read)
    result = {"schema": "yavo-rust-archive-verification/1", "status": "passed", "source_commit": COMMIT,
              "manifest_sha256": sha(MANIFEST.read_bytes()), "files": len(manifest["files"]),
              "archive": manifest["archive"], "historical_checkout": str(historical) if historical else None,
              "purpose": "manual historical reference; excluded from all product qualification"}
    if historical is not None:
        suffix = ".exe" if __import__("os").name == "nt" else ""
        binary = historical / ("compiler/target/release/yavo" + suffix)
        if not binary.is_file():
            raise ValueError("historical release compiler has not been rebuilt")
        result["stage0"] = {"path": str(binary), "bytes": binary.stat().st_size, "sha256": sha(binary.read_bytes())}
        result["tools"] = {tool: subprocess.check_output([tool, "--version"], text=True).strip()
                           for tool in ("rustc", "cargo")}
    if archive:
        archive.parent.mkdir(parents=True, exist_ok=True)
        if archive.exists() and archive.read_bytes() != data:
            raise ValueError("refusing to replace a different archive")
        archive.write_bytes(data)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical-root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    options = parser.parse_args()
    verify(options.historical_root, options.output, options.archive)


if __name__ == "__main__":
    main()

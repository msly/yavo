"""Only add verified assets to a specified existing GitHub draft. Never publish or overwrite."""
from __future__ import annotations

import json
import re
import subprocess

import package as pkg


def api(url, file=None):
    args = ["gh", "api", url]
    if file is not None:
        args += ["--method", "POST", "--input", str(file), "-H", "Content-Type: application/octet-stream"]
    return json.loads(subprocess.check_output(args))


def stage(folder, tag, sha, repo, draft_id, request=api):
    require = pkg.require
    require(re.fullmatch(r"[0-9A-Za-z._-]+/[0-9A-Za-z._-]+", repo) and
            re.fullmatch(r"[1-9][0-9]*", draft_id) and pkg.VERSION.fullmatch(tag), "invalid draft target")
    base = f"repos/{repo}"
    release = f"{base}/releases/{draft_id}"
    files = {path.name: path for path in sorted(folder.iterdir())}
    want = {name: "sha256:" + pkg.seed.sha256_file(path) for name, path in files.items()}

    def inspect():
        obj = request(f"{base}/git/ref/tags/{tag}")["object"]
        # Lightweight and annotated tags must both peel to the checked-out commit.
        for _ in range(8):
            if obj["type"] != "tag":
                break
            obj = request(f"{base}/git/tags/{obj['sha']}")["object"]
        require(obj["type"] == "commit" and obj["sha"] == sha, "remote tag moved")
        info = request(release)
        require(info["id"] == int(draft_id) and info["tag_name"] == tag and info["draft"] is True
                and info["published_at"] is None and not info.get("immutable"), "not the requested unpublished draft")
        seen = set()
        for asset in info["assets"]:
            name = asset["name"]
            require(name in want and name not in seen and asset["state"] == "uploaded"
                    and asset.get("digest") == want[name], "foreign or changed draft asset")
            seen.add(name)
        return seen

    # Check the draft ID, live tag and existing bytes before each write. Reruns can
    # resume a partial upload only if all existing assets still match exactly.
    for name, path in files.items():
        if name in inspect():
            continue
        result = request(f"https://uploads.github.com/{release}/assets?name={name}", file=path)
        require(result["name"] == name and result["state"] == "uploaded"
                and result.get("digest") == want[name], "upload not verified")
    require(inspect() == set(want), "incomplete draft")

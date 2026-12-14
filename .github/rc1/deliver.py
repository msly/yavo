"""One-shot Yavo RC1 delivery. Local mode is read-only, with no mutable target input."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'tools/release'))
import pipeline
import draft

require = pipeline.require
REPO = "msly/yavo"
BASE = "repos/" + REPO
SHA = "582d01de19b240d69ee878012bbae0cbb7e10ce4"
TAG = "v0.6.0-rc.1"
BRANCH = "release/rc1-publish-582d01d"
NATIVE = 49208201199
FULL = 49208197713
BUILDER = "d8814ecb2c81792af561da3c665335e100429a2d"
TARGETS = ("Linux x86_64", "macOS arm64", "Windows x86_64")
FULL_JOBS = {"Validation tier", "Agent evaluation preparation", "Round-five experiment evidence",
             "Independent Linux ASan and UBSan"} | {
                 f"{kind} {target}" for kind in ("Source-free Full", "Native Core") for target in TARGETS}
NATIVE_JOBS = {"native (aarch64-macos, macos-15, python3)", "native (x86_64-linux, ubuntu-24.04, python3)",
               "native (x86_64-windows, windows-2025, python)", "verify-only"}
CHECKS = {
    FULL: ("ci.yml", TAG, SHA, FULL_JOBS),
    NATIVE: ("rc1-native.yml", "release/rc1-native-582d01d", BUILDER, NATIVE_JOBS),
    49209074750: ("rc1-audit.yml", "release/rc1-audit-582d01d",
                  "0230997199688966b78b066249a926de7f01f29b", {"audit"}),
}
TITLE = f"Yavo {TAG} · Native compiler preview"
NAMES = {pipeline.asset_name(host, TAG) for host in pipeline.pkg.HOSTS}
ASSETS = NAMES | {name + ".sha256" for name in NAMES} | {"SHA256SUMS"}
READY = "ready-rc1-" + SHA


def public(path):
    with urlopen(f"https://api.github.com/{BASE}/{path}", timeout=15) as response:
        return json.load(response)


def gh(path, *, method="GET", data=None, raw=False, pages=False):
    args = ["gh", "api", BASE + "/" + path, "--method", method]
    if pages:
        args += ["--paginate", "--slurp"]
    if data is not None:
        args += ["--input", "-"]
    out = subprocess.check_output(args, input=json.dumps(data).encode() if data is not None else None,
                                  stderr=subprocess.PIPE if raw else None, timeout=90)
    return out if raw else json.loads(out)


def check_tag(api):
    for ref in ("tags/" + TAG, "heads/main"):
        item = api("git/ref/" + ref)
        require(item["ref"] == "refs/" + ref and item["object"]["type"] == "commit"
                and item["object"]["sha"] == SHA, "main or RC tag moved")


def qualify(api):
    check_tag(api)
    for run, (workflow, branch, sha, expected) in CHECKS.items():
        path = f"actions/runs/{run}"
        info = api(path)
        require(info["repository"]["id"] == 1467240913 and info["repository"]["full_name"] == REPO
                and info["id"] == run and info["event"] == "push" and info["head_branch"] == branch
                and info["head_sha"] == sha and info["path"] == ".github/workflows/" + workflow
                and info["actor"]["id"] == 3837731 and info["run_attempt"] == 1,
                f"unrecognized qualification run {run}")
        require(info["status"] == "completed" and info["conclusion"] == "success",
                f"run {run}: {info['status']} / {info['conclusion']}; release is blocked")
        jobs = api(path + "/jobs?per_page=100")
        require(jobs["total_count"] == len(jobs["jobs"]) == len(expected)
                and {j["name"] for j in jobs["jobs"]} == expected
                and all(j["status"] == "completed" and j["conclusion"] == "success"
                        and j["run_id"] == run and j["head_sha"] == sha for j in jobs["jobs"]),
                f"run {run}: not all required jobs passed")
        print(f"Qualified {run}: {len(expected)} jobs")


def pins():
    return json.loads((HERE / "artifacts.json").read_bytes())


def artifact_identity(api):
    records = api(f"actions/runs/{NATIVE}/artifacts?per_page=100")
    expected = pins()
    require(records["total_count"] == len(records["artifacts"]) == len(expected) == 4
            and set(expected) == {READY, *(f"native-{SHA}-{h}" for h in pipeline.pkg.HOSTS)},
            "native artifact set incomplete")
    observed = {}
    for a in records["artifacts"]:
        require(not a["expired"] and a["workflow_run"]["id"] == NATIVE
                and a["workflow_run"]["head_sha"] == BUILDER, "expired or foreign artifact")
        observed[a["name"]] = [a["id"], a["size_in_bytes"], a["digest"]]
    require(observed == expected, "artifact identity changed")
    return expected


def unpack(raw, identity, folder, filenames):
    _, size, checksum = identity
    require(len(raw) == size and checksum == "sha256:" + hashlib.sha256(raw).hexdigest(), "artifact ZIP digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(len(z.namelist()) == len(filenames) and set(z.namelist()) == filenames
                and sum(i.file_size for i in z.infolist()) < 32 * 1024 * 1024, "unsafe artifact inventory")
        folder.mkdir(parents=True)
        for name in filenames:
            (folder / name).write_bytes(z.read(name))


def materialize(api, tmp):
    expected = artifact_identity(api)
    for name, identity in expected.items():
        data = api(f"actions/artifacts/{identity[0]}/zip", raw=True)
        if name == READY:
            unpack(data, identity, tmp / "ready", ASSETS)
        else:
            filename = pipeline.asset_name(name.removeprefix(f"native-{SHA}-"), TAG)
            unpack(data, identity, tmp / "incoming" / name, {filename, filename + ".sha256", "smoke.json"})
    output = tmp / "checked"
    pipeline.collect(tmp / "incoming", output, TAG, SHA)
    require({p.name for p in output.iterdir()} == ASSETS and all((tmp / "ready" / name).read_bytes()
            == (output / name).read_bytes() for name in ASSETS), "assembly differs from three host receipts")
    return output


def owner(info, expected, draft_id, published=False):
    require(info["id"] == draft_id and info["author"]["login"] == "github-actions[bot]"
            and info["tag_name"] == TAG and info["prerelease"] is True
            and info["draft"] is (not published) and (info["published_at"] is not None) == published
            and info["target_commitish"] in (SHA, "main")
            and info["name"] == expected["name"] and info["body"].replace("\r\n", "\n") == expected["body"],
            "refusing foreign, edited or published release")


def assets_match(info, folder):
    require(len(info["assets"]) == len(ASSETS) and {a["name"] for a in info["assets"]} == ASSETS,
            "expected exactly seven draft assets")
    for a in info["assets"]:
        file = folder / a["name"]
        require(a["state"] == "uploaded" and a["size"] == file.stat().st_size
                and a["digest"] == "sha256:" + pipeline.digest(file), "asset incomplete or changed")


def deliver(api, files, run_id, upload):
    require(re.fullmatch("[1-9][0-9]*", run_id) and {p.name for p in files.iterdir()} == ASSETS,
            "invalid publishing context")
    qualify(api)
    artifact_identity(api)
    marker = f"<!-- yavo:rc1:{run_id}:{SHA} -->"
    notes = (HERE / "notes.md").read_text(encoding="utf-8").strip()
    require(all(name in notes for name in NAMES) and SHA in notes, "bad release notes")
    attrs = dict(tag_name=TAG, target_commitish=SHA, draft=True, prerelease=True, make_latest="false",
                 name=TITLE, body=notes + "\n\n" + marker)
    pages = api("releases?per_page=100", pages=True)
    require(isinstance(pages, list) and pages and all(isinstance(page, list) for page in pages), "bad releases response")
    matches = [item for page in pages for item in page if item["tag_name"] == TAG]
    require(len(matches) <= 1, "conflicting release records")
    check_tag(api)
    # Resume only the untouched draft created by this exact run, never another run or a human.
    item = matches[0] if matches else api("releases", method="POST", data=attrs)
    ident = item["id"]
    require(type(ident) is int and ident > 0, "invalid draft ID")
    owner(item, attrs, ident)
    path = f"releases/{ident}"

    def guarded(url, file=None):
        if file is not None:
            require(file.parent == files and file.name in ASSETS
                    and url == f"https://uploads.github.com/{BASE}/{path}/assets?name={file.name}", "wrong asset target")
            return upload(url, file=file)
        require(url in (BASE + "/" + path, BASE + "/git/ref/tags/" + TAG), "unexpected draft request")
        result = api(url.removeprefix(BASE + "/"))
        if url.endswith("/" + path):
            owner(result, attrs, ident)
        return result

    draft.stage(files, TAG, SHA, REPO, str(ident), request=guarded)
    qualify(api)
    artifact_identity(api)
    final = guarded(BASE + "/" + path)
    assets_match(final, files)
    check_tag(api)
    api(path, method="PATCH", data={"draft": False, "prerelease": True, "make_latest": "false"})
    result = api(path)
    owner(result, attrs, ident, published=True)
    assets_match(result, files)
    check_tag(api)
    print("Published prerelease", result["html_url"])


def validate_context(env):
    require(env.get("GITHUB_REPOSITORY") == REPO and env.get("GITHUB_REPOSITORY_ID") == "1467240913"
            and env.get("GITHUB_REF") == "refs/heads/" + BRANCH and env.get("GITHUB_EVENT_NAME") == "push"
            and env.get("GITHUB_ACTOR") == "msly" and env.get("GITHUB_ACTOR_ID") == "3837731"
            and env.get("GITHUB_TRIGGERING_ACTOR") == "msly" and env.get("GITHUB_ACTIONS") == "true",
            "unexpected trigger")
    event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_bytes())
    git = pipeline.pkg.git
    require(event["created"] is True and not event["forced"] and not event["deleted"]
            and event["after"] == env["GITHUB_SHA"] == git("rev-parse", "HEAD")
            and git("show", "-s", "--format=%P", "HEAD") == SHA
            and git("rev-parse", "refs/tags/" + TAG + "^{commit}") == SHA
            and not git("status", "--porcelain"), "wrong branch parent, tag or checkout")
    changed = set(git("diff", "--name-only", SHA, "HEAD").splitlines())
    require(changed == {".github/workflows/rc1-publish.yml"}
            | {".github/rc1/" + f for f in ("deliver.py", "test_delivery.py", "Makefile", "artifacts.json", "notes.md")},
            "release bridge must not modify the tagged code")


def main():
    if sys.argv[1:] == ["preflight"]:
        qualify(public)
        artifact_identity(public)
        return
    require(sys.argv[1:] in (["verify"], ["publish-rc1"]), "use preflight, verify or publish-rc1")
    validate_context(os.environ)
    publish = sys.argv[1:] == ["publish-rc1"]
    require(os.environ.get("GITHUB_JOB") == ("publish" if publish else "verify"), "wrong workflow job")
    qualify(gh)
    with tempfile.TemporaryDirectory() as tmp:
        files = materialize(gh, Path(tmp))
        print("Verified 3 native Hello receipts, 4 pinned artifact ZIPs, 7 release assets")
        if publish:
            deliver(gh, files, os.environ["GITHUB_RUN_ID"], draft.api)


if __name__ == "__main__":
    main()

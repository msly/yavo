"""Synthetic API and artifact controls for the one-time RC1 release bridge."""
from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
import zipfile

import deliver as d
import test_release as fixtures


class Service:
    def __init__(self):
        self.live = d.SHA
        self.releases = []
        self.requests = []
        self.pins = {}
        self.blobs = {}
        self.bad_digest = False
        self.stop = False
        self.fail_job = False
        self.attempt = 1
        self.wrong_source = False
        self.expired = False
        self.dropped = False
        self.was_published = False
        self.changed_job = False
        self.pending = False

    def __call__(self, path, method="GET", data=None, raw=False, pages=False):
        if method != "GET":
            self.requests.append((path, method, data))
            if path == "releases" and method == "POST":
                assert not self.releases
                assert data["draft"] is True and data["prerelease"] is True and data["make_latest"] == "false"
                assert data["tag_name"] == d.TAG and data["target_commitish"] == d.SHA
                self.releases.append(dict(data, author=dict(login='github-actions[bot]'), id=123,
                                         assets=[], immutable=False, published_at=None))
            else:
                assert (path, method) == ("releases/123", "PATCH")
                assert data == dict(draft=False, prerelease=True, make_latest="false")
                assert len(self.releases[0]["assets"]) == 7
                self.releases[0].update(**data, html_url="fake", published_at="test")
                self.was_published = True
            return deepcopy(self.releases[0])
        if path.startswith("git/ref/"):
            return {"ref": "refs/" + path.removeprefix("git/ref/"),
                    "object": {"sha": self.live, "type": "commit"}}
        if path == "releases?per_page=100":
            assert pages
            return [[], deepcopy(self.releases)]
        if path == "releases/123":
            return deepcopy(self.releases[0])
        if path.startswith("actions/artifacts/"):
            assert raw and path.endswith('/zip')
            return self.blobs[int(path.split('/')[2])]
        if path.startswith("actions/runs/"):
            run = int(path.split('/')[2])
            workflow, branch, sha, jobs = d.CHECKS[run]
            if path.endswith("artifacts?per_page=100"):
                assert run == d.NATIVE
                records = [dict(name=n, id=i, digest=h, size_in_bytes=size, expired=self.expired,
                                workflow_run=dict(id=run, head_sha=sha)) for n, (i, size, h) in self.pins.items()]
                return {"total_count": len(records), "artifacts": records}
            if path.endswith("jobs?per_page=100"):
                items = [dict(name=name, run_id=run, head_sha=sha, status="completed", conclusion="success")
                         for name in jobs]
                if self.fail_job:
                    items[0]["conclusion"] = "skipped"
                if self.dropped:
                    items.pop()
                return {"total_count": len(items), "jobs": items}
            return dict(repository=dict(id=1467240913, full_name=d.REPO), id=run, event="push",
                        head_branch=branch, head_sha="wrong" if self.wrong_source else sha,
                        path=".github/workflows/" + workflow, actor=dict(id=3837731), run_attempt=self.attempt,
                        status="in_progress" if self.pending else "completed", conclusion="success")
        raise AssertionError(path)

    def upload(self, url, file):
        assert url == f"https://uploads.github.com/{d.BASE}/releases/123/assets?name={file.name}"
        assert not self.was_published
        self.requests.append((url, "upload", file.name))
        asset = dict(name=file.name, state="uploaded", size=file.stat().st_size,
                     digest="sha256:" + d.pipeline.digest(file))
        self.releases[0]["assets"].append(asset)
        if self.stop:
            raise ConnectionError("lost acknowledgement")
        if self.changed_job:
            self.fail_job = True
        return dict(asset, digest="bad") if self.bad_digest else asset


class Delivery(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = self.root / "verified"
        self.files.mkdir()
        for name in d.ASSETS:
            (self.files / name).write_bytes(("mock-" + name).encode())
        self.api = Service()
        self.api.pins = {n:[i, 1, "fake"] for i,n in enumerate([d.READY]+[f"native-{d.SHA}-{h}" for h in d.pipeline.pkg.HOSTS])}
        patcher = patch.object(d, "pins", return_value=deepcopy(self.api.pins))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.enterContext(redirect_stdout(io.StringIO()))

    def send(self, run_id="12345"):
        d.deliver(self.api, self.files, run_id, self.api.upload)

    def test_success_creates_draft_then_seven_uploads_then_non_latest_prerelease(self):
        self.send()
        self.assertEqual([x[1] for x in self.api.requests], ["POST"]+["upload"]*7+["PATCH"])
        self.assertTrue(self.api.was_published)
        self.assertEqual({a["name"] for a in self.api.releases[0]["assets"]}, d.ASSETS)
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(len(self.api.requests), 9)

    def test_fail_closed_before_writes(self):
        for key, value in [("live","b"*40),("pending",True),("wrong_source",True),("attempt",2),
                           ("expired",True),("fail_job",True),("dropped",True)]:
            original = getattr(self.api, key)
            setattr(self.api,key,value)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.send()
            setattr(self.api,key,original)
        self.api.pins[d.READY][2] = "tampered"
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(self.api.requests, [])

    def test_missing_local_asset_cannot_create_draft(self):
        (self.files / "SHA256SUMS").unlink()
        with self.assertRaises(ValueError):
            self.send()
        self.assertFalse(self.api.requests)

    def partial(self):
        self.api.stop = True
        with self.assertRaises(ConnectionError):
            self.send()
        self.api.stop = False
        self.assertTrue(self.api.releases[0]["draft"])
        self.assertFalse(self.api.was_published)

    def test_same_run_identical_draft_can_resume_after_interruption(self):
        self.partial()
        self.send()
        self.assertEqual([q[1] for q in self.api.requests], ["POST"]+["upload"]*7+["PATCH"])

    def test_foreign_id_edited_or_published_record_never_touched(self):
        self.partial()
        with self.assertRaises(ValueError):
            self.send("98765")
        original = self.api.releases[0]
        for field, value in (("author",dict(login="other")),("name","different"),("body","edited"),
                             ("target_commitish","other"),("prerelease",False),("draft",False),
                             ("published_at","today"),("immutable",True)):
            self.api.releases[0]=dict(original,**{field:value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.send()
        self.api.releases=[original,original]
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(len(self.api.requests),2)

    def test_reject_partial_corruption(self):
        self.partial()
        self.api.releases[0]["assets"][0]["digest"]="bad"
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(len(self.api.requests),2)

    def test_bad_digest_never_publishes(self):
        self.api.bad_digest=True
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(len(self.api.requests), 2)
        self.assertFalse(self.api.was_published)

    def test_qualification_changed_mid_upload_blocks_publication(self):
        self.api.changed_job=True
        with self.assertRaises(ValueError):
            self.send()
        self.assertFalse(self.api.was_published)

    def test_wrong_actor_ref_or_extra_source_changes_are_rejected(self):
        event = self.root / "event.json"
        event.write_text(json.dumps(dict(created=True, deleted=False, forced=False, after="d"*40)))
        env = dict(GITHUB_REPOSITORY=d.REPO, GITHUB_REPOSITORY_ID="1467240913",
                   GITHUB_REF="refs/heads/" + d.BRANCH, GITHUB_EVENT_NAME="push",
                   GITHUB_ACTOR="msly", GITHUB_TRIGGERING_ACTOR="msly", GITHUB_ACTOR_ID="3837731",
                   GITHUB_ACTIONS="true", GITHUB_EVENT_PATH=str(event), GITHUB_SHA="d"*40)
        paths = [".github/workflows/rc1-publish.yml"] + [".github/rc1/"+f for f in (
                  "deliver.py", "Makefile", "test_delivery.py", "notes.md", "artifacts.json")]
        def git(*args):
            if args == ("rev-parse","HEAD"):
                return "d"*40
            if args[0] in ("rev-parse","show"):
                return d.SHA
            if args[0]=="status":
                return ""
            self.assertEqual(args[0],"diff")
            return "\n".join(paths)
        with patch.object(d.pipeline.pkg,"git",side_effect=git):
            d.validate_context(env)
            for key in ("GITHUB_REF","GITHUB_ACTOR","GITHUB_REPOSITORY_ID","GITHUB_TRIGGERING_ACTOR","GITHUB_SHA"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    d.validate_context(dict(env,**{key:"other"}))
            paths.append("tools/release/pipeline.py")
            with self.assertRaises(ValueError):
                d.validate_context(env)

    def test_no_ordinary_local_context_can_write(self):
        with self.assertRaises(ValueError):
            d.validate_context({})


class Inventory(fixtures.BundleFixture):
    def setUp(self):
        super().setUp()
        self.api=Service()
        with patch.object(fixtures,"SHA",d.SHA):
            for host in d.pipeline.pkg.HOSTS:
                self.bundle(host,d.TAG,d.SHA)
        d.pipeline.collect(self.incoming,self.dist,d.TAG,d.SHA)
        folders={f.name:f for f in self.incoming.iterdir()}
        folders[d.READY]=self.dist
        for i,(key,folder) in enumerate(folders.items()):
            with io.BytesIO() as stream:
                with zipfile.ZipFile(stream,"w") as archive:
                    for file in folder.iterdir():
                        archive.writestr(file.name,file.read_bytes())
                blob=stream.getvalue()
            self.api.pins[key]=[i,len(blob),"sha256:"+hashlib.sha256(blob).hexdigest()]
            self.api.blobs[i]=blob

    def test_exact_receipts_and_assembly(self):
        with patch.object(d,"pins",return_value=deepcopy(self.api.pins)):
            path=d.materialize(self.api,self.root/"fresh")
            self.assertEqual({f.name for f in path.iterdir()},d.ASSETS)

    def test_changed_zip_or_wrong_provenance(self):
        with patch.object(d,"pins",return_value=deepcopy(self.api.pins)):
            self.api.blobs[0]+=b"bad"
            with self.assertRaisesRegex(ValueError,"digest mismatch"):
                d.materialize(self.api,self.root/"fresh")
            self.api.pins[d.READY][0]=123
            with self.assertRaisesRegex(ValueError,"identity changed"):
                d.materialize(self.api,self.root/"again")

    def test_incompatible_combined_zip_still_rejected_after_valid_digest(self):
        i=self.api.pins[d.READY][0]
        with io.BytesIO() as stream:
            with zipfile.ZipFile(stream,"w") as archive:
                for file in self.dist.iterdir():
                    archive.writestr(file.name,b"wrong")
            blob=stream.getvalue()
        self.api.blobs[i]=blob
        self.api.pins[d.READY]=[i,len(blob),"sha256:"+hashlib.sha256(blob).hexdigest()]
        with patch.object(d,"pins",return_value=deepcopy(self.api.pins)), self.assertRaisesRegex(ValueError,"assembly differs"):
            d.materialize(self.api,self.root/"fresh")


if __name__=="__main__":
    main(verbosity=2)

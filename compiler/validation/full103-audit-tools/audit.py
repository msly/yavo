#!/usr/bin/env python3
"""Read-only archive audit. Never loads or executes archived code or binaries.

Source inputs are immutable Git blobs at HEAD. Imported oracle code is restricted
to the matching, trusted checkout. Runner paths are strings, not local paths.
External tools and deleted temporary products remain explicit evidence limits.
"""
import argparse
import base64
import collections
import copy
import datetime
import hashlib
import importlib
import io
import json
import ntpath
import posixpath
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import urllib.request
import urllib.error
import urllib.parse
import zipfile

sys.dont_write_bytecode = True
ROOT = Path.cwd()
OUT = ROOT / "build/full103-current-full-audit"
HEAD = "415faae8a563affb0be0e222987b5d691c2e36bd"
RUN = 48527428018
CHECK_SUITE = 131182461953
NINE = ("driver", "diagnostics", "driverjson", "driveremit", "buildemit", "buildtarget", "runtarget", "cliinfo", "process")
SUMMARY = ("verify", "fix", "allocations")
GIT = {}


def h(data):
    return hashlib.sha256(data).hexdigest()


def need(condition, why):
    if not condition:
        raise ValueError(why)


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def blob(name):
    if name not in GIT:
        GIT[name] = subprocess.check_output(["git", "show", HEAD + ":" + name], cwd=ROOT)
    return GIT[name]


def safe(name):
    p = PurePosixPath(name)
    return bool(p.parts) and not p.is_absolute() and ".." not in p.parts


def scan(stream, keep=False):
    sha, size, chunks = hashlib.sha256(), 0, []
    while data := stream.read(1024 * 1024):
        sha.update(data)
        size += len(data)
        if keep:
            chunks.append(data)
    return (sha.hexdigest(), size), b"".join(chunks) if keep else None


def fetch_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "yavo-public-artifact-audit"}), timeout=90) as response:
        return json.load(response)


def artifact_rows(metadata):
    """Accept a raw GitHub artifacts response or the retained CI metadata bundle."""
    payload = metadata.get("response", metadata)
    if isinstance(payload.get("artifacts"), dict):
        payload = payload["artifacts"]
        payload = payload.get("response", payload)
    need(isinstance(payload.get("artifacts"), list), "official artifacts metadata response")
    return payload["artifacts"]


def download(meta):
    path = OUT / (meta["name"] + ".zip")
    if not path.exists():
        temporary = path.with_suffix(".part")
        urls = ["https://nightly.link/msly/yavo/actions/runs/" + str(RUN) + "/" + path.name,
                "https://nightly.link/msly/yavo/suites/" + str(CHECK_SUITE) + "/artifacts/" + str(meta["id"])]
        transfer_path = OUT / "download-transfers.json"
        transfers = json.loads(transfer_path.read_bytes()) if transfer_path.exists() else []
        for url in urls:
            record = {"at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                      "artifact_id": meta["id"], "artifact_name": meta["name"], "method": "GET", "public_url": url}
            try:
                response = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "yavo-public-artifact-audit"}), timeout=60)
            except urllib.error.HTTPError as error:
                data = error.read()
                record.update(status=error.code, response_bytes=len(data), response_sha256=h(data),
                              response_body=data.decode("utf-8", "replace"))
                transfers.append(record)
                save(transfer_path, transfers)
                if error.code != 404:
                    raise
                continue
            with response, temporary.open("wb") as dest:
                target = urllib.parse.urlsplit(response.geturl())
                record.update(status=response.status, final_origin=target.scheme + "://" + target.netloc,
                              final_path=target.path, content_type=response.headers.get("Content-Type"))
                for data in iter(lambda: response.read(1024 * 1024), b""):
                    dest.write(data)
            with temporary.open("rb") as source:
                identity, _ = scan(source)
            accepted = identity == (meta["digest"].removeprefix("sha256:"), meta["size_in_bytes"])
            record.update(actual_sha256=identity[0], actual_bytes=identity[1], official_identity_matched=accepted)
            transfers.append(record)
            save(transfer_path, transfers)
            need(accepted, "official downloaded ZIP digest/size")
            temporary.replace(path)
            break
        need(path.exists(), "all public download routes returned 404 for " + meta["name"])
    return path


class Archives:
    def __init__(self, platform):
        self.platform = platform
        self.windows = platform == "windows-2025"
        self.pm = ntpath if self.windows else posixpath
        self.files, self.dirs, self.readers, self.raw, self.archives = {}, set(), {}, {}, []
        self.root = self.base = None
        self.checked_commands, self.checked_identities = set(), 0
        self.external, self.missing = {}, {}
        self.unavailable_commands = {}
        self.relative_claims = {}
        self.oracle_claims = {}

    def norm(self, path):
        value = self.pm.normpath(str(path))
        return value.replace("\\", "/") if self.windows else value

    def join(self, *parts):
        return self.pm.normpath(self.pm.join(*map(str, parts)))

    def member(self, path):
        path = self.norm(path)
        if path == self.base:
            return ""
        if path.startswith(self.base + "/"):
            return path[len(self.base) + 1:]
        return None

    def read(self, name):
        if name in self.raw:
            return self.raw[name]
        archive, original = self.readers[name]
        return archive.read(original)

    def json(self, name):
        return json.loads(self.read(name))

    def path_data(self, path):
        name = self.member(path)
        if name in self.files:
            return self.read(name)
        norm = self.norm(path)
        if norm.startswith(self.root + "/") and name is None:
            return blob(norm[len(self.root) + 1:])
        raise FileNotFoundError(str(path))

    def identify(self, path, expected, context="identity", required=True):
        name, norm = self.member(path), self.norm(path)
        if name in self.files:
            actual = self.files[name]
        elif norm.startswith(self.root + "/") and name is None:
            data = blob(norm[len(self.root) + 1:])
            actual = (h(data), len(data))
        else:
            bucket = self.missing if name is not None else self.external
            bucket[norm] = {"expected": expected, "context": context}
            need(not required, context + " unavailable bytes: " + repr(path))
            return False
        digest = expected if isinstance(expected, str) else expected["sha256"]
        need(actual[0] == digest and (isinstance(expected, str) or "bytes" not in expected or actual[1] == expected["bytes"]), context + " byte mismatch: " + repr(path))
        self.checked_identities += 1
        return True

    def add_zip(self, path, metadata):
        with path.open("rb") as source:
            identity, _ = scan(source)
        need(identity == (metadata["digest"].removeprefix("sha256:"), metadata["size_in_bytes"]), "official ZIP identity: " + path.name)
        archive = zipfile.ZipFile(path)
        seen, payload, entries = set(), 0, []
        for info in archive.infolist():
            name = info.filename
            need(safe(name) and name not in seen, "unsafe/duplicate ZIP member: " + repr(name))
            seen.add(name)
            if info.is_dir():
                self.dirs.add(name.rstrip("/"))
                continue
            with archive.open(info) as stream:
                dig, _ = scan(stream)
            need(dig[1] == info.file_size, "ZIP file size")
            if name in self.files:
                need(self.files[name] == dig, "overlapping ZIP bytes: " + name)
            self.files[name], self.readers[name] = dig, (archive, name)
            entries.append([name, dig[1], dig[0]])
            payload += dig[1]
        save(OUT / (self.platform + "-" + metadata["name"].split("-" + self.platform)[0] + "-members.json"), entries)
        summary = {k: metadata[k] for k in ("id", "name", "digest", "size_in_bytes")}
        summary.update(files=len(entries), payload_bytes=payload, member_index_sha256=h(json.dumps(sorted(entries), separators=(",", ":")).encode()), zip_crc_checked=True)
        self.archives.append(summary)
        print(json.dumps({"zip": metadata["name"], "files": len(entries), "payload": payload}), flush=True)

    def mount_tar(self, slug):
        name = "selfhost-" + slug + ".tar.gz"
        prefix = "selfhost-" + slug
        meta = self.json(name + ".json")
        need(meta["schema"] == "yavo-application-evidence-package/1" and meta["archive"] == name and meta["member_prefix"] == prefix, name + " metadata")
        need(self.files[name] == (meta["sha256"], meta["bytes"]), name + " tar binding")
        counts, seen, entries, hardlinks = collections.Counter(), set(), [], 0
        with tarfile.open(fileobj=io.BytesIO(self.read(name)), mode="r|gz") as archive:
            for info in archive:
                member = info.name
                need(safe(member) and member.startswith(prefix + "/") and member not in seen, name + " member name: " + repr(member))
                seen.add(member)
                if info.isdir():
                    counts["directories"] += 1
                    self.dirs.add(member)
                    entries.append([member, "directory"])
                    continue
                if info.islnk():
                    need(info.linkname in self.files and info.linkname in seen and info.size == 0, "tar hardlink target")
                    identity = self.files[info.linkname]
                    self.files[member] = identity
                    if info.linkname in self.raw:
                        self.raw[member] = self.raw[info.linkname]
                    counts["files"] += 1
                    hardlinks += 1
                    entries.append([member, "hardlink", info.linkname, identity[1], identity[0]])
                    continue
                need(info.isfile(), name + " special/link member: " + repr(member))
                # Keep raw logs, JSON and small sources, but only hash large products.
                keep = info.size <= 1024 * 1024 or member.endswith((".json", ".bin", ".stdout", ".stderr"))
                with archive.extractfile(info) as stream:
                    identity, data = scan(stream, keep)
                need(identity[1] == info.size, "tar payload size")
                self.files[member] = identity
                if keep:
                    self.raw[member] = data
                counts["files"] += 1
                counts["payload_bytes"] += info.size
                entries.append([member, "file", identity[1], identity[0]])
        need(all(counts[k] == meta[k] for k in ("files", "directories", "payload_bytes")), name + " complete member inventory")
        save(OUT / (self.platform + "-" + prefix + "-members.json"), entries)
        return {"sha256": meta["sha256"], "bytes": meta["bytes"], **counts, "hardlinks": hardlinks,
                "member_index_sha256": h(json.dumps(entries, separators=(",", ":")).encode()), "metadata_sha256": self.files[name + ".json"][0]}

    def command(self, record, raw_name=None):
        if raw_name is None:
            raw_name = self.member(record["stdout"]["path"])
            need(raw_name is not None, "command stream outside archive")
            raw_name = str(PurePosixPath(raw_name).parent / "command.json")
        raw = self.json(raw_name)
        candidate = {k: v for k, v in record.items() if k != "id"}
        need(raw == candidate or raw == record, "exact command record: " + raw_name)
        need(record["timed_out"] is False and type(record["exit_code"]) is int and record.get("launch_error") is None, "command completion: " + raw_name)
        result = []
        for stream in ("stdout", "stderr"):
            value = record[stream]
            if "path" in value:
                need(self.member(value["path"]) == str(PurePosixPath(raw_name).parent / (stream + ".bin")), "raw stream log path: " + raw_name)
                self.identify(value["path"], value, raw_name + ":" + stream)
                data = self.path_data(value["path"])
            else:
                member = str(PurePosixPath(raw_name).parent / stream)
                data = self.read(member)
                need((h(data), len(data)) == (value["sha256"], value["bytes"]) and base64.b64decode(value["base64"], validate=True) == data, raw_name + ":" + stream)
            result.append(data)
        stdin = record.get("stdin", {})
        if "sha256" in stdin:
            self.identify(stdin["path"], stdin, "raw stdin")
        self.checked_commands.add(raw_name)
        return tuple(result)

    def bind_tree(self, value, context="receipt"):
        if isinstance(value, dict):
            if isinstance(value.get("path"), str) and isinstance(value.get("sha256"), str):
                # Historical snapshots and deleted temporary files are recorded as
                # unavailable; existing archive/repository bytes must always match.
                if self.pm.isabs(value["path"]):
                    self.identify(value["path"], value, context, required=False)
                elif "/expected/" in context:
                    self.oracle_claims[context] = value
                else:
                    self.relative_claims[context] = value
            if {"argv", "cwd", "stdout", "stderr", "exit_code"} <= value.keys() and "path" in value["stdout"]:
                if context == "process/child_build" and self.member(value["stdout"]["path"]) is None:
                    self.unavailable_commands[context] = {"record": value, "reason": "producer kept the child-build command/streams only in a deleted TemporaryDirectory"}
                    return
                self.command(value)
                return
            for key, child in value.items():
                self.bind_tree(child, context + "/" + key)
        elif isinstance(value, list):
            for i, child in enumerate(value):
                self.bind_tree(child, context + "/" + str(i))


def adapt_oracle(oracle, a):
    if hasattr(oracle, "frontend"):
        adapt_oracle(oracle.frontend, a)
    if hasattr(oracle, "spelling"):
        def spelling(case, directory=None):
            if case.get("input_mode") == "absolute":
                return a.join(directory, case["input"]) if directory is not None else "@ABS/" + case["input"]
            return case.get("input_spelling", case["input"])
        oracle.spelling = spelling
        def display(case, path, directory=None):
            entry = spelling(case, directory)
            if path == case["input"]:
                return entry
            relative = PurePosixPath(path).relative_to(PurePosixPath(case["input"]).parent).as_posix()
            position = max(entry.rfind("/"), entry.rfind("\\"))
            return entry[:position + 1] + relative
        oracle.display_path = display


def producer_binding(a, report, boot, receipt_sha):
    qualification = report["bootstrap"]
    need(qualification["receipt_sha256"] == receipt_sha and qualification["reference_mode"] == "frozen-fixtures", "CLI bootstrap binding")
    need(qualification["full_fixtures"]["cases"] == 2241, "CLI full qualification")
    stages = {"stage1": boot["inputs"]["subset_compiler"]["sha256"], "stage2": boot["stages"]["stage2_sha256"]}
    producers = report.get("drivers") or [{"id": k, **v} for k, v in report["producers"].items()]
    need({p["id"] for p in producers} == set(stages) and len(producers) == 2, "CLI two producers")
    for p in producers:
        need(p["sha256"] == stages[p["id"]], "CLI provider identity")
        a.identify(p["path"], p, "CLI provider")
    for path, digest in report.get("input_identities", {}).items():
        a.identify(path, digest, "bound CLI input", required=a.member(path) is not None or a.norm(path).startswith(a.root + "/"))
    return producers


def contracts(a):
    sys.path.insert(0, str(ROOT / "tools/ci"))
    modules = {name: importlib.import_module("selfhost_" + name) for name in NINE}
    driver = modules["driver"]
    host = {"ubuntu-24.04": "x86_64-linux", "macos-15": "aarch64-macos", "windows-2025": "x86_64-windows"}[a.platform]
    platform = {"ubuntu-24.04": "linux", "macos-15": "darwin", "windows-2025": "win32"}[a.platform]
    driver.host_key = lambda: host
    bound = {}
    manifest = driver.frozen_inputs(bound)
    manifest, _ = driver.promote_historical_driver(manifest, bound)
    manifest, oracle, _ = driver.promote_driverjson(manifest, "driver49", bound)
    manifest, _ = driver.promote_buildemit(manifest, bound)
    if a.windows:
        # These two reviewed promotions choose path spelling/C golden at producer
        # runtime. Reconstruct that platform selection without changing os.name.
        amendment = json.loads(blob("selfhost/tests/p0sanitize99/driver49-location.json"))
        for case in manifest["cases"]:
            if case.get("promotion"):
                document = case["expected"]["document"]
                document["file"] = ntpath.normpath(document["file"])
                for item in document["sources"]:
                    item["path"] = ntpath.normpath(item["path"])
            if "export_c" in case:
                case["export_c"] = amendment["products"]["windows"]["after"]
    result = {"driver": (manifest, oracle, [c for c in manifest["cases"] + driver.supplemental_inputs(bound) if platform in c["platforms"]])}
    m, o, _ = modules["diagnostics"].load_effective(bound)
    m, _, _ = driver.promote_driverjson(m, "diagnostics50", bound)
    supplement, legacy = modules["diagnostics"].load_supplement(bound)
    result["diagnostics"] = (m, o, [c for c in m["cases"] if platform in c["platforms"]], supplement, legacy)
    m, o = modules["driverjson"].load_contract(bound)
    result["driverjson"] = (m, o, [c for c in m["cases"] if platform in c["platforms"]])
    m, o, sources = modules["driveremit"].load_contract(bound)
    result["driveremit"] = (m, o, [c for c in m["cases"] if not a.windows or not c.get("posix")], sources)
    m, o, sources, snapshots = modules["buildemit"].contract(bound)
    result["buildemit"] = (m, o, [c for c in m["cases"] if platform in c.get("platforms", ("linux", "darwin", "win32"))], sources, snapshots)
    m, o, sources, controls = modules["buildtarget"].load_contract(bound)
    result["buildtarget"] = (m, o, {stage: modules["buildtarget"].selected(m["cases"], stage, platform, host) for stage in ("stage1", "stage2")}, sources)
    m, prior, o, _ = modules["runtarget"].load_contract(bound)
    _, cases = modules["runtarget"].cases_for(m, prior, host, platform)
    result["runtarget"] = (m, o, cases, prior["sources"])
    m = modules["cliinfo"].load_contract()
    result["cliinfo"] = (m, None, m["cases"])
    m = modules["process"].load_contract()
    result["process"] = (m, None, [c for c in m["scenarios"] if platform in c["platforms"]] + m["rejects"])
    for values in result.values():
        if values[1] is not None:
            adapt_oracle(values[1], a)
    return modules, result, host, platform


def check_cli(a, slug, boot, contract, module, host):
    report = a.json("selfhost-" + slug + "/receipt.json")
    need(report["status"] == "passed" and report.get("failed", 0) == 0, slug + " receipt status")
    producer_binding(a, report, boot, a.files["selfhost/receipt.json"][0])
    before = len(a.checked_commands)
    prior_commands = set(a.checked_commands)
    # First bind every raw command and actual archived identity, including controls.
    a.bind_tree(report, slug)
    m, oracle, selected, *rest = contract
    expected_ids = {stage: [c["id"] for c in (selected[stage] if isinstance(selected, dict) else selected)] for stage in ("stage1", "stage2")}
    if slug == "process":
        expected_rows = {(stage, c["id"], mode) for stage in expected_ids for c in selected for mode in (["check"] if c in m["rejects"] else m["modes"])}
        actual_rows = {(r["driver"], r["id"], r["mode"]) for r in report["cases"]}
    else:
        expected_rows = {(stage, name) for stage, names in expected_ids.items() for name in names}
        actual_rows = {(r["driver"], r["id"]) for r in report["cases"]}
    need(expected_rows == actual_rows and len(report["cases"]) == len(expected_rows), slug + " complete frozen case inventory")
    need(report["case_count"] == report["passed"] == len(expected_rows), slug + " receipt totals")
    rows = list(report["cases"])
    if slug == "diagnostics":
        text_ids = {c["id"] for c in selected if c["kind"] == "json"}
        supplement = contract[3]
        need({(r["driver"], r["id"]) for r in report["text_cases"]} == {(s, n) for s in expected_ids for n in text_ids}, "complete legacy text cases")
        need({(r["driver"], r["id"]) for r in report["supplemental_cases"]} == {(s, c["id"]) for s in expected_ids for c in supplement["cases"]}, "complete legacy CLI supplement")
        rows += report["text_cases"] + report["supplemental_cases"]
    compared = 0
    for row in rows:
        need(row["passed"] is True and not row.get("failures"), slug + ":" + row["id"] + " recorded checks")
        pool = selected[row["driver"]] if isinstance(selected, dict) else selected
        if row.get("mode") == "legacy_cli":
            pool = contract[3]["cases"]
        case = next(c for c in pool if c["id"] == row["id"])
        command = row.get("command") or row["commands"]["test"]
        stdout, stderr = a.command(command)
        code, cwd = command["exit_code"], command["cwd"]
        if slug in ("driverjson", "runtarget"):
            source_map = m["sources"] if slug == "driverjson" else rest[0]
            source_spec = source_map[case["source"]]
            expected_sources = [{k: item[k] for k in ("path", "bytes", "sha256")} for item in source_spec["files"]]
            need(row["sources"] == expected_sources, slug + " frozen source identity inventory")
            after = {item["path"]: item for item in expected_sources}
            mutations = []
            for replacement in source_spec.get("setup", {}).get("replacements", []):
                name = replacement["path"]
                data = replacement["text"].encode()
                original = after[name]
                mutations.append({"path": name, "bytes_before": original["bytes"], "sha256_before": original["sha256"],
                                  "bytes_after": len(data), "sha256_after": h(data), "fifo_reader_connected_before_mutation": True})
                after[name] = {"path": name, "bytes": len(data), "sha256": h(data)}
            if mutations:
                snapshot = row["snapshot"]
                need(snapshot["applicable"] and snapshot["reader_connected"] and not snapshot["errors"] and snapshot["mutations"] == mutations, "snapshot frozen before/after mutation identities")
            for i, identity in enumerate(row.get("sources", [])):
                a.identify(a.join(cwd, identity["path"]), after[identity["path"]], slug + " final source resolved against command cwd")
                a.relative_claims.pop(slug + "/cases/" + str(report["cases"].index(row)) + "/sources/" + str(i), None)
        if slug == "driver":
            need(row["expected"] == case["expected"], "driver frozen expectation")
            if case.get("promotion"):
                need(not oracle.check_output({"exit": 0, "document": case["expected"]["document"], "stderr": ""}, stdout, stderr, code), "promoted driver JSON")
                stdout = b""
            need(not module.check_streams(command, stdout, stderr, case["expected"], case), "driver frozen streams")
            if "program" in row:
                child = row["program"]
                out, err = a.command(child)
                need(not module.check_streams(child, out, err, case["expected"]["program"], {}), "driver child streams")
            if "export_c" in case:
                need(all(row["generated_c"][k] == v for k, v in case["export_c"].items()) and row["generated_c"]["sha256"] == row["standalone_c"]["sha256"], "driver frozen exported C")
        elif slug == "diagnostics":
            if row["mode"] == "legacy_cli":
                expected = case["expected"]
                need(row["expected"] == expected, "legacy CLI frozen expectation")
                need(code == expected["exit"] and not stdout, "legacy CLI exit/stdout")
                need((b"usage:" in stderr and stderr.endswith(b"\n")) if expected["stderr"] == "usage" else stderr == expected["stderr"].encode(), "legacy CLI stderr")
                legacy = contract[4]
                if "output" in case:
                    target = a.member(a.join(cwd, case["output"]))
                    if expected["output"] == "frozen_c":
                        data = (legacy.ROOT / "expected.c").read_bytes()
                        need(a.files[target] == (h(data), len(data)), "legacy CLI frozen output bytes")
                    else:
                        need(target not in a.files and target not in a.dirs, "legacy CLI rejected output absent")
            elif row["mode"] == "text":
                expected = oracle.legacy(case, cwd)
                need(row["expected"] == expected and (code, stdout, stderr) == (expected["exit"], expected["stdout"].encode(), expected["stderr"].encode()), "legacy diagnostic streams")
            else:
                expected = oracle.evaluate(case, cwd)
                if "repair_warning" in case:
                    expected["document"].update(diagnostics=[case["repair_warning"]], warning_count=1)
                if case.get("promotion"):
                    need(not oracle.check_output(expected, stdout, b"", 0) and code == case["expected"]["exit"] and stderr == case["expected"]["stderr"].encode(), "promoted diagnostic streams")
                else:
                    need(row["expected"] == expected and not oracle.check_output(expected, stdout, stderr, code), "frozen diagnostic JSON")
        elif slug in ("driverjson", "runtarget"):
            sources = m["sources"] if slug == "driverjson" else rest[0]
            need(not oracle.check_result(sources[case["source"]], case, stdout, stderr, code, cwd), slug + " frozen raw streams")
            if "program" in row:
                child = row["program"]
                out, err = a.command(child)
                child_case = {"json": False, "phase": "driver", "expected": case["expected"]["program"]}
                need(not oracle.check_result(sources[case["source"]], child_case, out, err, child["exit_code"], cwd), "driverjson child frozen streams")
        elif slug == "driveremit":
            need(not module.check_streams(case["expect"], rest[0][case["source"]], oracle, code, stdout, stderr), "driveremit frozen streams")
            for key in ("original", "mutated"):
                if key in row:
                    expected = m["products"][case["source"]] if key == "original" else case["post_mutation_c"]
                    need(row[key] == expected, "driveremit frozen C snapshot")
                    name = str(PurePosixPath(a.member(command["stdout"]["path"])).parent.parent / (key + ".c"))
                    need(a.files[name] == (expected["sha256"], expected["bytes"]), "driveremit actual C snapshot")
        elif slug == "buildemit":
            source_name = case.get("source", m["default_source"])
            source = rest[0][source_name]
            program = case.get("program", m["default_program"]).replace("@default", PurePosixPath(source["input"]).stem + (".exe" if a.windows else "")).replace("@exe", ".exe" if a.windows else "")
            c_name = case.get("c", m["default_c"]).replace("@exe", ".exe" if a.windows else "")
            if case["expected"] == "launch":
                need(code == 3 and stderr.startswith(b"cannot start pinned C toolchain: ") and stderr.endswith(b"\n"), "buildemit launch stderr")
                need(not oracle.check_output({"exit": code, "document": module.previous.document(source, oracle)}, stdout, b"", code), "buildemit launch frontend JSON")
            else:
                module.check_streams(case, source, oracle, command, stdout, stderr, program, None)
            log_root = a.pm.dirname(a.pm.dirname(command["stdout"]["path"]))
            for key in ("original", "mutated"):
                if key in row:
                    expected = m["source_products"][source_name] if key == "original" else rest[1][case["barrier"]]["post_mutation_c"]
                    need(row[key] == expected, "buildemit frozen C snapshot")
                    a.identify(a.join(log_root, key + ".c"), expected, "buildemit actual C snapshot")
            for key, path in (("export", a.join(cwd, c_name)), ("binary", a.join(cwd, program)),
                              ("pdb", a.join(cwd, a.pm.splitext(program)[0] + ".pdb")),
                              ("private_backend_c", a.join(log_root if case.get("retry") else cwd, "backend-input.c"))):
                if key in row:
                    a.identify(path, row[key], "buildemit " + key)
            if "program" in row["commands"]:
                child = row["commands"]["program"]
                out, err = a.command(child)
                need(child["exit_code"] == 0 and out == case["program_stdout"].encode() and not err, "buildemit child streams")
        elif slug == "buildtarget":
            guard = case.get("expected")
            if case["kind"] == "volume" and row["case_insensitive"]:
                guard = "program_pdb_conflict"
            if case["kind"] == "usage":
                need(code == 2 and not stdout and stderr.startswith(((case["diagnostic"] + "\n") if case["diagnostic"] else "").encode() + b"usage:") and stderr.endswith(b"\n"), "buildtarget usage")
            elif case["kind"] == "passthrough":
                need(code == (75 if a.windows else 143) and not stdout and not stderr, "buildtarget child status")
            else:
                status, error = (3, b"cannot write output\n") if guard == "export_exists" else (2, (module.GUARDS[guard] + "\n").encode()) if guard else (3, b"cannot read input\n") if case["kind"] == "read" else (1, b"") if case["kind"] == "frontend" else (0, b"")
                need(code == status and stderr == error, "buildtarget status/diagnostic")
                if "--json" in case["args"] and case["kind"] != "read":
                    source = rest[0][case.get("source", m["source"])]
                    need(not oracle.check_output({"exit": code, "document": module.previous.document(source, oracle)}, stdout, b"", code), "buildtarget frozen JSON")
                else:
                    need(not stdout, "buildtarget stdout")
            if "product" in row:
                product = row["product"]
                a.identify(a.join(cwd, product["name"]), product, "target executable")
            if "pdb" in row:
                a.identify(a.join(cwd, row["pdb"]["name"]), row["pdb"], "target Debug PDB")
            if "export" in row:
                need(row["export"] == m["product"], "target-independent frozen C")
                a.identify(a.join(cwd, case["export"]), row["export"], "target persistent C")
            if "program" in row["commands"]:
                child = row["commands"]["program"]
                out, err = a.command(child)
                need(child["exit_code"] == 0 and out == b"42\n" and not err, "target native child streams")
        elif slug == "cliinfo":
            version = re.search(rb"(?m)^zig_version\s*=\s*(\S+)", blob("compiler/toolchain.lock"))[1].decode()
            # execute() canonicalizes cwd, while the fixture constructs environment
            # values before resolve(). Preserve original TEMP spelling, including
            # Windows 8.3 names and macOS /var -> /private/var aliases.
            scratch = command["environment"]["TEMP" if a.windows else "TMPDIR"]
            fixture_cwd = a.pm.dirname(scratch)
            need(a.pm.basename(scratch) == "scratch" and a.pm.basename(fixture_cwd) == case["id"]
                 and a.pm.basename(a.pm.dirname(fixture_cwd)) == row["driver"], "cliinfo original fixture spelling")
            need(row["environment"] == {k: v for k, v in command["environment"].items() if k not in ("PATH", "SYSTEMROOT")}, "cliinfo raw environment binding")
            tokens = {"@installed": report["installed_home"], "@fresh": a.join(fixture_cwd, "fresh-home")}
            def expand_home(value):
                for token, replacement in tokens.items():
                    if value == token or value.startswith(token + "/"):
                        return replacement + value[len(token):]
                return value
            zigpath = ""
            if "path_home" in case:
                value = expand_home(case["path_home"])
                join = module.join_path
                zigpath = join(join(join(value, "toolchains"), "zig-" + host + "-" + version), "zig" + (".exe" if a.windows else ""))
            def expand(value):
                return value.replace("@zig_path", zigpath).replace("@zig", version)
            help_text = "\n".join(m["help_lines"]).replace("@host", host).replace("@exe", "zig" + (".exe" if a.windows else "")).replace("@zig", version) + "\n"
            version_text = m["version_line"].replace("@zig", version).replace("@runtime12", h(blob("compiler/runtime/yavo_rt.h"))[:12]) + "\n"
            expected = case["expected"]
            target = {"@help": help_text, "@version": version_text}.get(expected["stdout"], expand(expected["stdout"]))
            need(code == expected["exit"] and stdout == target.encode(), "cliinfo frozen stdout/status")
            need(stderr == expand(expected["stderr"]).encode() if "stderr" in expected else stderr.startswith(expand(expected["stderr_prefix"]).encode()), "cliinfo frozen stderr")
        elif slug == "process":
            if row["mode"] == "check":
                need(code == 1 and not stdout and stderr.split(b"\n", 1)[0].decode() == case["first_line"], "process frozen rejection")
            else:
                need(code == 0 and not stderr and stdout == case["stdout"].encode(), "process frozen streams")
        compared += 1
    if slug == "process" and not a.windows:
        probes = report["posix_group_setup"]
        need(probes["passed"] and probes["build"]["exit_code"] == 0, "POSIX group probe build")
        for mode in ("normal", "deny"):
            row = probes[mode]
            out, err = a.command(row["command"])
            outcome = json.loads(out)
            need(row["passed"] and row["command"]["exit_code"] == 0 and err == b"child\n" and row["run_with"] == outcome and row["parent_setpgid_calls"] == 0 and row["child_setpgid_calls"] == 1, "POSIX group raw outcome")
            if mode == "normal":
                target = row["target_identity"]
                need(outcome == {"result": 0, "errno": 0, "exit": 0, "signal": 0, "timed_out": False} and row["target_executed"] and target["pid"] > 0 and target["pgid"] == target["pid"], "POSIX process group leader")
            else:
                need(outcome["result"] == 2 and outcome["errno"] == 1 and row["target_executed"] is False and row["target_identity"] is None, "POSIX group setup refusal")
    referenced = a.checked_commands - prior_commands
    all_raw = {n for n in a.files if n.startswith("selfhost-" + slug + "/") and n.endswith("/command.json")}
    for name in sorted(all_raw):
        a.command(a.json(name), name)
    return {"cases": len(report["cases"]), "observable_rows_rechecked": compared,
            "raw_commands_bound": len(a.checked_commands) - before,
            "raw_commands_referenced_by_receipt": len(referenced), "additional_raw_commands_bound": sorted(all_raw - referenced),
            "receipt_sha256": a.files["selfhost-" + slug + "/receipt.json"][0],
            "scope": "exact archived command/stream bytes, frozen case inventory and stream oracle; archived input/product identities"}


def auxiliary_bootstrap(a, boot):
    prefix = a.member(boot["work"])
    checks = {r["id"]: r for r in boot["checks"]}
    required = {"embedded_runtime_freshness", "locked_zig", "seed_compiler", "build_yavo_frontend",
                "self_compilation_fixed_point", "stage3_binary_reproduces_stage2", "lexer_units", "lexer_units_selfhost",
                "input_output_guard", "existing_output_guard", "dot_alias_output_guard", "hardlink_output_guard",
                "symlink_output_guard", "inputs_unchanged_during_run"}
    need(set(checks) == required and len(checks) == len(boot["checks"]), "exact bootstrap auxiliary inventory")
    skipped = {k for k, v in checks.items() if v["passed"] is not True}
    need(not skipped or (a.windows and skipped == {"symlink_output_guard"} and checks["symlink_output_guard"].get("status") == "skipped"), "bootstrap auxiliary pass/skip boundary")
    start = len(a.checked_commands)
    for name in sorted(a.files):
        if name.startswith(prefix + "/commands/") and name.endswith("/command.json"):
            record = a.json(name)
            a.command(record, name)
            need(record["environment"]["YAVO_ALLOC_CHECK"] == record["environment"]["YAVO_NO_CACHE"] == "1", "full command allocation/cache environment")
            if len(record["argv"]) > 1 and record["argv"][1] in ("check", "emit-c"):
                need(record["environment"]["PATH"] == "", "compiler PATH isolation")
    for key in ("compiler_bundle", "lexer_unit_bundle"):
        bundle = boot["inputs"][key]
        for part in bundle["parts"]:
            need(h(blob("selfhost/" + part["file"])) == part["sha256"], "compiler bundle source")
            a.identify(a.join(bundle["directory"], part["file"]), part["sha256"], "compiler bundle copied bytes")
    def command(label, code=0, expected=None):
        record = a.json(prefix + "/commands/" + label + "/command.json")
        out, err = a.command(record, prefix + "/commands/" + label + "/command.json")
        need(record["exit_code"] == code, "bootstrap command exit: " + label)
        if expected is not None:
            need((out, err) == expected, "bootstrap command output: " + label)
        return record, out, err
    version = re.search(rb"(?m)^zig_version\s*=\s*(\S+)", blob("compiler/toolchain.lock"))[1]
    _, out, _ = command("zig-version")
    need(out.strip() == version, "recorded locked Zig version")
    command("embedded-runtime-freshness")
    for label in ("build-seed-compiler", "seed-emit-stage1", "build-selfhost", "stage1-check-self", "stage1-emit-stage2", "build-stage2", "stage2-emit-stage3", "build-stage3", "seed-emit-lexer-unit", "build-lexer-unit", "lexer-unit-stage1-emit", "lexer-unit-stage2-emit"):
        command(label)
    work = boot["work"]
    seed = boot["inputs"]["seed_compiler"]["compiler"]["path"]
    stage1 = boot["inputs"]["subset_compiler"]["path"]
    filename = "yavo-selfhost" + (".exe" if a.windows else "")
    stage2, stage3 = (a.join(work, "stages", stage, filename) for stage in ("stage2", "stage3"))
    source = boot["inputs"]["compiler_bundle"]["path"]
    c1, c2, c3 = a.join(work, "stage1.c"), a.join(work, "stages/stage2/yavo-selfhost.c"), a.join(work, "stages/stage3/yavo-selfhost.c")
    cc = [boot["inputs"]["zig"]["path"], "cc", "-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s", "-I", a.join(a.root, "compiler/runtime")]
    expected = {"build-seed-compiler": [*cc, boot["inputs"]["seed"]["path"], "-o", seed],
                "seed-emit-stage1": [seed, "emit-c", source, "-o", c1], "build-selfhost": [*cc, c1, "-o", stage1],
                "stage1-check-self": [stage1, "check", source], "stage1-emit-stage2": [stage1, "emit-c", source, "-o", c2],
                "build-stage2": [*cc, c2, "-o", stage2], "stage2-emit-stage3": [stage2, "emit-c", source, "-o", c3],
                "build-stage3": [*cc, c3, "-o", stage3]}
    for label, argv in expected.items():
        record = a.json(prefix + "/commands/" + label + "/command.json")
        need(record["argv"] == argv and a.norm(record["cwd"]) == a.root, "bootstrap exact producer invocation: " + label)
    command("run-lexer-unit", expected=(b"lexer tests passed\n", b""))
    lexer = boot["lexer_selfhost_unit"]
    need(lexer["deterministic_c"] is True and [m["mode"] for m in lexer["modes"]] == ["debug", "release"] and lexer["generated_c"]["sha256"] == lexer["stage2_c"]["sha256"], "selfhost lexer inventory/fixed C")
    a.bind_tree(lexer, "selfhost lexer")
    for row in lexer["modes"]:
        command("lexer-unit-" + row["mode"] + "-build")
        command("lexer-unit-" + row["mode"] + "-run", expected=(b"lexer tests passed\n", b""))
    original = b"fn main() { println(1) }\n"
    sentinel = b"existing output must not be overwritten even for a valid input\n"
    for name, expected in (("guard-source.yv", original), ("hardlink-output.c", original), ("existing-output.c", sentinel)):
        need(a.files[prefix + "/" + name] == (h(expected), len(expected)), "bootstrap preserved guard bytes")
    for label, code in (("guard-source-output", 2), ("guard-existing-output", 3), ("guard-dot-alias", 3), ("guard-hardlink", 3)):
        command(label, code)
    if "symlink_output_guard" not in skipped:
        command("guard-symlink", 3)
    zig = boot["inputs"]["zig"]
    a.identify(zig["path"], zig, "external locked Zig executable", required=False)
    return {"checks": len(checks), "skipped": sorted(skipped), "raw_commands_bound": len(a.checked_commands) - start,
            "guard_bytes": 3, "lexer_execution_rows": 3, "external_zig_bytes_reverified": False}


def original_suites(a, boot):
    specs = [("selfhost/patterns53/originals/receipt.json", "patterns53/cases.json", True, None),
             ("selfhost/tuples55-originals/receipt.json", "tuples55/originals.json", True, None),
             ("selfhost/options56-originals/receipt.json", "options56/originals.json", True, None),
             ("selfhost/references57-originals/receipt.json", "references57/originals.json", True, None),
             ("selfhost/references57-borrow-originals/receipt.json", "references57/borrow-originals.json", True, None),
             ("selfhost/options56-drop-timing/receipt.json", "options56/cases.json", False, "options56_while_let_owned_sources_and_exits"),
             ("selfhost/patterns53/focused/receipt.json", "patterns53/cases.json", False, "patterns53_drop_before_body")]
    results = {}
    runtime = blob("compiler/runtime/yavo_rt.h").decode("utf-8")
    exe = ".exe" if a.windows else ""
    flags = {"debug": ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O0", "-g"],
             "release": ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s"]}
    for name, relative, originals, focused in specs:
        report = a.json(name)
        manifest_data = blob("selfhost/tests/" + relative)
        manifest = json.loads(manifest_data)
        cases = manifest["originals" if originals else "cases"]
        if focused:
            cases = [c for c in cases if c["id"] == focused]
        need(report["schema"] == "yavo-patterns53-verification/1" and report["role"] == "selfhost" and report["passed"] and report["sources_unchanged"], name + " receipt")
        need(not report["checks_only"] and report["modes"] == ["debug", "release"] and [r["id"] for r in report["rows"]] == [c["id"] for c in cases], name + " complete inventory")
        inputs = report["inputs"]
        need(inputs["manifest"]["sha256"] == h(manifest_data) and inputs["compiler"]["sha256"] == boot["stages"]["stage2_sha256"] and inputs["bootstrap_receipt"]["sha256"] == a.files["selfhost/receipt.json"][0], name + " source/provider bindings")
        a.bind_tree(inputs, name + " inputs")
        work = report["work"]
        product_count, observers = 0, 0
        for case, row in zip(cases, report["rows"]):
            source_rel = case.get("repository_file", "selfhost/tests/" + case.get("file", ""))
            source = a.join(a.root, source_rel)
            source_raw = blob(source_rel)
            if "source_sha256" in case:
                need(h(source_raw) == case["source_sha256"], "unchanged original source")
            need(row["kind"] == case["kind"] and row["passed"], "original case identity")
            check = row["check"]
            out, err = a.command(check)
            expected = 0 if case["kind"] == "run" else 1
            need(check["argv"] == [inputs["compiler"]["path"], "check", source] and check["exit_code"] == expected and check["environment"].get("PATH") == "", "original frontend invocation")
            need(row["expected_exit"] == expected and (expected == 0 or case["diagnostic"].encode() in re.findall(rb"\b[EU][0-9]{4}\b", err)), "original diagnostic")
            if case["kind"] != "run":
                need(not row["products"], "rejected original products")
                continue
            generated = a.join(work, case["id"] + ".c")
            out, err = a.command(row["emit"])
            need(row["emit"]["argv"] == [inputs["compiler"]["path"], "emit-c", source, "-o", generated] and row["emit"]["exit_code"] == 0 and not out and not err, "original emit")
            a.identify(generated, row["c"], "original generated C")
            flavors = ["normal"]
            if "live_blocks_at_output" in case:
                flavors.append("drop-observer")
                markers = case["live_blocks_at_output"]
                observer = row["observer"]
                need(observer["expected"] == markers and observer["all_markers_required"] is True and observer["failure_exit"] == 103, "destructor observer contract")
                anchor = "static int yv_rt_exit(void) {"
                need(runtime.count(anchor) == 1, "runtime exit anchor")
                observed = runtime.replace(anchor, "static int yv_patterns53_events = 0;\n" + anchor + "\n" + f"    if (yv_patterns53_events != {len(markers)}) yv_exit_process(103);")
                anchor = "static void yv_out_bytes(const yv_out *o, const char *p, size_t n) {"
                need(observed.count(anchor) == 1, "runtime output anchor")
                injected = []
                for text, count in markers.items():
                    need(re.fullmatch("[a-z0-9]+", text), "observer marker")
                    injected.append(f'    if (n == {len(text)} && memcmp(p, "{text}", {len(text)}) == 0) {{\n' + f"        if (yv_live_blocks != {count}) yv_exit_process(103);\n" + "        ++yv_patterns53_events;\n    }")
                observed = observed.replace(anchor, anchor + "\n" + "\n".join(injected)).encode()
                # write_text uses the producer OS's newline convention.
                if a.windows:
                    observed = observed.replace(b"\n", b"\r\n")
                need(a.path_data(observer["runtime"]["path"]) == observed, "exact reconstructed destructor observer runtime")
                observers += 1
            need([(p["mode"], p["flavor"]) for p in row["products"]] == [(m, f) for m in ("debug", "release") for f in flavors], "original build product inventory")
            for product in row["products"]:
                mode, flavor = product["mode"], product["flavor"]
                binary = a.join(work, case["id"] + "-" + mode + "-" + flavor + exe)
                include = a.join(a.root, "compiler/runtime") if flavor == "normal" else a.join(work, "observed-runtime")
                out, err = a.command(product["build"])
                need(product["build"]["argv"] == [inputs["zig"]["path"], "cc", *flags[mode], "-I", include, generated, "-o", binary] and product["build"]["exit_code"] == 0, "original product build command")
                a.identify(binary, product["binary"], "original native product")
                run = product["run"]
                out, err = a.command(run)
                expected_stdout = blob(case["stdout_file"]) if "stdout_file" in case else case["stdout"].encode()
                expected_cwd = a.join(work, case["id"] + "-" + mode + "-" + flavor + "-cwd") if case.get("isolated_cwd") else a.pm.dirname(source) if originals else a.root
                need(run["argv"] == [binary, *case.get("args", [])] and a.norm(run["cwd"]) == a.norm(expected_cwd) and run["exit_code"] == 0 and out == expected_stdout and err == case.get("stderr", "").encode() and product["passed"], "original product frozen I/O")
                if "stdin_file" in case:
                    need(a.path_data(run["stdin"]["path"]) == blob(case["stdin_file"]), "original frozen stdin bytes")
                product_count += 1
        need(report["summary"] == {"cases": len(cases), "passed": len(cases), "products": product_count, "failed": 0}, "original exact totals")
        results[name] = {"cases": len(cases), "products": product_count, "observers_reconstructed": observers,
                         "receipt_sha256": a.files[name][0], "manifest_sha256": h(manifest_data)}
    return results


def corpus_classifications(a, boot):
    name = "selfhost/frozen-corpus.json"
    report = a.json(name)
    raw = blob("selfhost/tests/original-corpus.json")
    need(h(raw) == "a6fef66afce2c2e2d87c6a7df3cd5b98e5bb33f41516c4e945db88931d5669b0", "frozen original corpus inventory")
    originals = json.loads(raw)["files"]
    positive = [c for c in json.loads(blob("selfhost/tests/cases.json"))["cases"] if c["kind"] in ("run", "panic")]
    need(report["schema"] == "yavo-frozen-core-corpus/1" and report["reference_mode"] == "frozen-fixtures" and report["passed"] and not report["failures"], "frozen corpus qualification")
    for path, digest in report["inputs"].items():
        a.identify(path, digest, "frozen corpus input")
    need([r["path"] for r in report["originals"]] == [c["path"] for c in originals], "complete original corpus order")
    for case, row in zip(originals, report["originals"]):
        need(row["sha256"] == case["sha256"] == h(blob(case["path"])) and row["expected_accept"] == case["stage0_accepted"] and row["passed"], "original corpus source/classification")
        observed = row["selfhost"]
        need(observed["exit"] == (0 if case["stage0_accepted"] else 1) and (case["stage0_accepted"] or observed["code"] is not None), "original corpus recorded outcome")
    need([r["id"] for r in report["positive_fixtures"]] == [c["id"] for c in positive], "complete positive fixture order")
    for case, row in zip(positive, report["positive_fixtures"]):
        source = blob("selfhost/tests/" + case["file"])
        need(row["file"] == case["file"] and row["kind"] == case["kind"] and row["sha256"] == h(source) and row["passed"] and row["selfhost"]["exit"] == 0, "positive fixture source/outcome")
        if "source_prefix" in case:
            prefix = blob("selfhost/" + case["source_prefix"])
            need(row["source_prefix"] == case["source_prefix"] and row["prefix_sha256"] == h(prefix) and row["assembled_sha256"] == h(prefix + source), "positive assembled input")
    need(report["summary"] == {"originals": {"total": len(originals), "passed": len(originals)}, "positive_fixtures": {"total": len(positive), "passed": len(positive)}}, "frozen corpus summary")
    return {"originals": len(originals), "accepted": sum(c["stage0_accepted"] for c in originals), "positive_fixtures": len(positive),
            "receipt_sha256": a.files[name][0], "manifest_sha256": h(raw),
            "scope": "exact frozen source bytes, inventories and recorded classifications; the producer did not archive complete original subprocess streams"}


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=("ubuntu-24.04", "macos-15", "windows-2025"), required=True)
    parser.add_argument("--output-dir", type=Path, default=OUT,
                        help="artifact, member-index and audit directory; defaults to build/full103-current-full-audit")
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    OUT = args.output_dir.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    need(not subprocess.check_output(["git", "diff", "--name-only", HEAD, "--", "tools/ci", "selfhost", "compiler/runtime", "compiler/toolchain.lock"], cwd=ROOT), "trusted oracle checkout differs from producer")
    a = Archives(args.platform)
    mods, contract, host, platform = contracts(a)
    if args.prepare_only:
        print(json.dumps({"status": "prepared", "head": HEAD, "platform": args.platform, "contracts": list(contract)}))
        return
    metadata_path = args.metadata or OUT / (args.platform + "-artifacts-api.json")
    if not metadata_path.exists():
        need(args.download, "provide metadata or explicitly enable download after platform completion")
        save(metadata_path, fetch_json("https://api.github.com/repos/msly/yavo/actions/runs/" + str(RUN) + "/artifacts?per_page=100"))
    metadata = json.loads(metadata_path.read_bytes())
    for prefix in ("full-fixtures", "full-native"):
        name = prefix + "-" + args.platform + "-" + HEAD
        matches = [x for x in artifact_rows(metadata) if x["name"] == name]
        need(len(matches) == 1 and not matches[0]["expired"], "missing unique official archive: " + name)
        meta = matches[0]
        need(meta.get("workflow_run", {}).get("head_sha", HEAD) == HEAD and meta.get("workflow_run", {}).get("id", RUN) == RUN, "official artifact producer run/head")
        path = download(meta) if args.download else OUT / (name + ".zip")
        a.add_zip(path, meta)
    boot = a.json("selfhost/receipt.json")
    a.root = a.norm(boot["inputs"]["seed"]["path"]).rsplit("/selfhost/seed/", 1)[0]
    a.base = a.root + "/compiler/target/ci"
    import frozen_archive
    # This legacy independent checker compares all 2241 frozen cases directly.
    frozen = frozen_archive.qualify(a, a.files, HEAD, args.platform)
    need(frozen["verified"], "full fixture audit: " + repr(frozen["problems"]))
    auxiliaries = auxiliary_bootstrap(a, boot)
    originals = original_suites(a, boot)
    corpus = corpus_classifications(a, boot)
    packages = {slug: a.mount_tar(slug) for slug in NINE}
    native = {slug: check_cli(a, slug, boot, contract[slug], mods[slug], host) for slug in NINE}
    summaries = {}
    for slug in SUMMARY:
        name = "selfhost-" + slug + "/receipt.json"
        report = a.json(name)
        need(report["status"] == "passed", slug + " summary receipt")
        producer_binding(a, report, boot, a.files["selfhost/receipt.json"][0])
        a.bind_tree(report, slug)
        by_stage = {stage: [r["case"] for r in report["cases"] if r["producer"] == stage] for stage in ("stage1", "stage2")}
        need(by_stage["stage1"] == by_stage["stage2"] and len(set(by_stage["stage1"])) == len(by_stage["stage1"]), slug + " summary inventory parity")
        summaries[slug] = {"receipt_sha256": a.files[name][0], "cases": len(report["cases"]), "by_stage": by_stage,
                           "scope": "provider/bootstrap and available source/saved-stream byte bindings; original subprocess records and temporary products not fully archived"}
    report = {"schema": "yavo-full103-readonly-archive-audit/1", "status": "passed_with_explicit_evidence_limits", "head_sha": HEAD, "run_id": RUN,
              "platform": args.platform, "recorded_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "archives": a.archives, "full_fixtures": frozen["full_fixtures"], "packages": packages,
              "bootstrap_auxiliary": auxiliaries, "originals_and_destructor_timing": originals,
              "frozen_corpus_classifications": corpus,
              "native_raw_cli": native, "native_summary_cli": summaries,
              "raw_command_records_bound": len(a.checked_commands), "actual_identity_bindings": a.checked_identities,
              "external_dependencies_unverified": a.external, "unavailable_temporary_identities": a.missing,
              "unavailable_raw_command_evidence": a.unavailable_commands,
              "unresolved_relative_identity_claims": a.relative_claims,
              "oracle_expectation_identity_claims": {"count": len(a.oracle_claims),
                  "index_sha256": h(json.dumps(a.oracle_claims, sort_keys=True, separators=(",", ":")).encode()),
                  "scope": "frozen expected JSON source fields checked by the stream oracle; not assertions about final filesystem paths"},
              "scope": {"archived_code_executed": False, "archived_binaries_executed": False,
                        "full_gate_rerun": False, "byte_audit_of_archived_evidence": True,
                        "original_inode_and_timing_semantics": "recorded by CI; ZIP/tar content cannot recreate original filesystem identities or timing",
                        "other_dedicated_artifacts": "applications, data CLI, cache and sanitizers have separate audits"}}
    save(OUT / (args.platform + "-audit.json"), report)
    print(json.dumps({"status": report["status"], "platform": args.platform, "full_cases": 2241,
                      "commands": len(a.checked_commands), "identity_bindings": a.checked_identities}), flush=True)


if __name__ == "__main__":
    main()

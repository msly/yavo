#!/usr/bin/env python3
"""Adversarial reader fixtures only; these tests make no native execution claim."""
import copy
import hashlib
import json
import unittest

import selfhost_fix_snapshot_evidence as gate


class Fixture:
    def __init__(self, system="Linux"):
        self.payload = {}
        self.work = "/fixture"
        self.posix = system != "Windows"
        magic = b"\x7fELF" if system == "Linux" else b"MZ" if system == "Windows" else b"\xcf\xfa\xed\xfe"
        compiler = self.put("/compiler", magic + b"reader fixture, never executable")
        helper = self.put(self.work + "/binaries/snapshot" + ("" if self.posix else ".exe"),
                          magic + b"helper fixture, never executable")
        if not self.posix:
            self.put(self.work + "/binaries/snapshot.pdb", gate.PDB_MAGIC + b"reader fixture, not native debug symbols")
        emitted = self.put(self.work + "/binaries/snapshot.c", b"/* reader-only fixture */\n")
        self.evidence = {"schema": "yavo-fix-snapshot-evidence/1", "producer": "candidate", "compiler": compiler,
            "work": self.work, "platform": {"system": system, "os_name": "posix" if self.posix else "nt"},
            "origin_revision": gate.REVISION, "origin_file": "compiler/src/fix.rs",
            "original_text_disposition": copy.deepcopy(gate.TEXT_DISPOSITION), "inputs": {},
            "helper": helper, "generated_c": emitted, "commands": [], "observations": {}}
        self.receipt = {"producers": {"candidate": compiler}, "snapshot_evidence": {"candidate": self.evidence}}
        for name, data in (("snapshot.yv", gate.FIXTURE.read_bytes()), ("fix.tests.txt", gate.EXCERPT.read_bytes()),
                           ("old", b"old"), ("new", b"new"), ("fix", b"fix"), ("bad", b"bad"),
                           ("cli-original.yv", gate.CLI_SOURCE)):
            self.evidence["inputs"][name] = self.put(self.work + "/inputs/" + name, data)
        self.command("build", ["/compiler", "build", "/fixture/inputs/snapshot.yv", "--emit-c", emitted["path"],
                               "-o", helper["path"]], 0, self.work, build=True)
        d = self.work + "/cases/stale"; target = d + "/source.yv"
        self.state("stale-old", d, {"source.yv": b"old"})
        self.stamp("stale-stamp", target)
        self.state("stale-new", d, {"source.yv": b"new"})
        self.replace("stale-replace", target, "old", "fix")
        self.state("stale-after", d, {"source.yv": b"new"})
        self.put(target, b"new")
        if self.posix:
            d = self.work + "/cases/permissions"; target = d + "/source.yv"
            self.state("permissions-before", d, {"source.yv": b"old"}, mode=0o640)
            self.stamp("permissions-stamp", target)
            self.replace("permissions-replace", target, "old", "new", 0)
            self.state("permissions-after", d, {"source.yv": b"new"}, mode=0o640)
            linked = {"source.yv": b"new", "linked.yv": target}
            self.stamp("permissions-symlink", d + "/linked.yv", 2)
            self.state("permissions-symlink", d, linked)
            self.stamp("permissions-hard-stamp", target)
            hard = {**linked, "hard.yv": b"new"}
            self.state("permissions-hard-before", d, hard, links=2)
            self.replace("permissions-hard-replace", target, "new", "bad")
            self.state("permissions-hard-after", d, hard, links=2)
            self.stamp("permissions-readonly-stamp", target)
            self.state("permissions-readonly-before", d, linked, mode=0o444)
            self.replace("permissions-readonly-replace", target, "new", "bad")
            self.state("permissions-readonly-after", d, linked, mode=0o444)
            self.put(target, b"new")
        d = self.work + "/cases/cli"; target = d + "/source.yv"
        self.state("cli-readonly-before", d, {"source.yv": gate.CLI_SOURCE}, mode=0o444)
        self.command("cli-readonly", ["/compiler", "fix", target, "--json"], 4, d, err=gate.PUBLICATION_ERROR)
        self.state("cli-readonly-after", d, {"source.yv": gate.CLI_SOURCE}, mode=0o444)
        if self.posix:
            self.state("cli-hard-before", d, {"source.yv": gate.CLI_SOURCE, "hard.yv": gate.CLI_SOURCE}, links=2)
            self.command("cli-hard", ["/compiler", "fix", target, "--json"], 4, d, err=gate.PUBLICATION_ERROR)
            self.state("cli-hard-after", d, {"source.yv": gate.CLI_SOURCE, "hard.yv": gate.CLI_SOURCE}, links=2)
        self.put(target, gate.CLI_SOURCE)
        self.evidence["files"] = [self.identity(p) for p in sorted(self.payload) if p.startswith(self.work + "/")]
        self.refresh()

    def identity(self, path):
        data = self.payload[path]
        return {"path": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    def put(self, path, data):
        self.payload[path] = data
        return self.identity(path)

    def command(self, name, args, code, cwd, out=b"", err=b"", build=False):
        folder = self.work + "/commands/" + name
        env = {"YAVO_ALLOC_CHECK": "1"}
        if build:
            env.update(YAVO_NO_CACHE="1", YAVO_NO_PCH="1", YAVO_CC="",
                       ZIG_GLOBAL_CACHE_DIR=self.work + "/empty-caches/global", ZIG_LOCAL_CACHE_DIR=self.work + "/empty-caches/local")
        tree = {"complete": True, "kind": "posix-session-process-group", "leader_pid_reserved_until_cleanup": True,
                "after_cleanup": [{"state": "Z"}]} if self.posix else {
                "complete": True, "kind": "win32-job", "created_suspended": True, "attached_before_resume": True,
                "breakaway_allowed": False, "kill_on_job_close": True, "after_cleanup": {"active_processes": 0}}
        record = {"argv": args, "cwd": cwd, "exit_code": code, "timed_out": False, "launch_error": None,
                  "timeout_seconds": 300 if build else 30, "stdin": {"kind": "devnull"}, "environment": env,
                  "process_tree": tree, "stdout": self.put(folder + "/stdout.bin", out), "stderr": self.put(folder + "/stderr.bin", err)}
        self.evidence["commands"].append({"id": name, "command": record})
        self.put(folder + "/command.json", json.dumps(record).encode())

    def stamp(self, name, target, code=0):
        self.command(name, [self.evidence["helper"]["path"], "stamp", target], code,
                     target.rsplit("/", 1)[0], out=b"retained-stamp" if code == 0 else b"")

    def replace(self, name, target, before, after, code=4):
        self.command(name, [self.evidence["helper"]["path"], "replace", target, "retained-stamp",
                           self.work + "/inputs/" + before, self.work + "/inputs/" + after], code, target.rsplit("/", 1)[0])

    def state(self, name, directory, entries, mode=0o640, links=1):
        values = {}
        folder = self.work + "/observations/" + name
        for filename, data in entries.items():
            item = {"mode": mode, "device": 1, "inode": 2, "links": links, "mtime_ns": 1, "size": len(data)}
            if isinstance(data, bytes):
                item.update(kind="file", content=self.put(folder + "/" + str(len(values)) + ".bin", data))
            else:
                item.update(kind="symlink", target=data)
            values[filename] = item
        self.evidence["observations"][name] = self.put(folder + "/state.json", json.dumps({"directory": directory, "entries": values}).encode())

    def refresh(self):
        def walk(value):
            if isinstance(value, dict):
                if set(value) == {"path", "bytes", "sha256"}:
                    value.update(self.identity(value["path"]))
                else:
                    for item in value.values(): walk(item)
            elif isinstance(value, list):
                for item in value: walk(item)
        walk(self.receipt)
        for row in self.evidence["commands"]:
            self.payload[self.work + "/commands/" + row["id"] + "/command.json"] = json.dumps(row["command"]).encode()
        walk(self.receipt)
        self.payload[self.work + "/evidence.json"] = json.dumps(self.evidence).encode()

    def tamper_state(self, name, mutate):
        path = self.evidence["observations"][name]["path"]
        value = json.loads(self.payload[path]); mutate(value["entries"])
        self.payload[path] = json.dumps(value).encode(); self.refresh()

    def replay(self):
        return gate.replay_snapshot_evidence(self.receipt, self.payload.__getitem__)


class SnapshotEvidenceTests(unittest.TestCase):
    def test_complete_posix_original_assertions(self):
        result = Fixture().replay()
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["counts"]["fully_replayed_original_assertion_evaluations"], 8)
        self.assertEqual(result["counts"]["original_assertions_with_text_disposition"], 1)

    def test_foreign_windows_is_selected_by_saved_binary_and_platform(self):
        result = Fixture("Windows").replay()
        self.assertEqual(result["producers"]["candidate"]["platform"], "Windows")
        self.assertEqual(result["producers"]["candidate"]["commands"], 4)

    def test_windows_debug_requires_the_pdb_inventory_entry(self):
        fixture = Fixture("Windows")
        path = fixture.work + "/binaries/snapshot.pdb"
        fixture.evidence["files"] = [item for item in fixture.evidence["files"] if item["path"] != path]
        fixture.refresh()
        with self.assertRaisesRegex(ValueError, "exact saved file inventory"):
            fixture.replay()

    def test_windows_debug_rehashes_actual_pdb_bytes(self):
        fixture = Fixture("Windows")
        fixture.payload[fixture.work + "/binaries/snapshot.pdb"] += b"corruption"
        with self.assertRaisesRegex(ValueError, "artifact identity"):
            fixture.replay()

    def test_windows_debug_rejects_resigned_invalid_pdb_header(self):
        fixture = Fixture("Windows")
        fixture.payload[fixture.work + "/binaries/snapshot.pdb"] = b"not a PDB"
        fixture.refresh()
        with self.assertRaisesRegex(ValueError, "Windows Debug PDB header"):
            fixture.replay()

    def test_windows_debug_rejects_wrong_pdb_basename(self):
        fixture = Fixture("Windows")
        old = fixture.work + "/binaries/snapshot.pdb"
        new = fixture.work + "/binaries/snapshot.exe.pdb"
        fixture.payload[new] = fixture.payload.pop(old)
        next(item for item in fixture.evidence["files"] if item["path"] == old)["path"] = new
        fixture.refresh()
        with self.assertRaisesRegex(ValueError, "exact saved file inventory"):
            fixture.replay()

    def test_windows_debug_rejects_an_additional_pdb(self):
        fixture = Fixture("Windows")
        fixture.evidence["files"].append(fixture.put(fixture.work + "/binaries/other.pdb", gate.PDB_MAGIC))
        fixture.refresh()
        with self.assertRaisesRegex(ValueError, "exact saved file inventory"):
            fixture.replay()

    def test_posix_does_not_accept_windows_debug_sidecars(self):
        fixture = Fixture()
        fixture.evidence["files"].append(fixture.put(fixture.work + "/binaries/snapshot.pdb", gate.PDB_MAGIC))
        fixture.refresh()
        with self.assertRaisesRegex(ValueError, "exact saved file inventory"):
            fixture.replay()

    def test_snapshot_helper_paths_remain_fixed(self):
        fixture = Fixture("Windows")
        fixture.evidence["helper"]["path"] = fixture.work + "/binaries/renamed.exe"
        fixture.payload[fixture.evidence["helper"]["path"]] = fixture.payload[fixture.work + "/binaries/snapshot.exe"]
        fixture.refresh()
        with self.assertRaisesRegex(ValueError, "exact helper product paths"):
            fixture.replay()

    def test_darwin_format(self):
        self.assertEqual(Fixture("Darwin").replay()["status"], "passed")

    def test_mode_assertion_cannot_be_resigned_away(self):
        fixture = Fixture(); fixture.tamper_state("permissions-after", lambda rows: rows["source.yv"].update(mode=0o644))
        with self.assertRaisesRegex(ValueError, "0640"): fixture.replay()

    def test_readonly_original_requires_exact_0444(self):
        fixture = Fixture(); fixture.tamper_state("permissions-readonly-before", lambda rows: rows["source.yv"].update(mode=0o400))
        with self.assertRaisesRegex(ValueError, "0444"): fixture.replay()

    def test_complete_directory_rejects_extra_file(self):
        fixture = Fixture(); fixture.tamper_state("stale-after", lambda rows: rows.update(leaked=copy.deepcopy(rows["source.yv"])))
        with self.assertRaisesRegex(ValueError, "directory membership"): fixture.replay()

    def test_hardlink_identity_is_not_only_equal_contents(self):
        fixture = Fixture(); fixture.tamper_state("permissions-hard-before", lambda rows: rows["hard.yv"].update(inode=3))
        with self.assertRaisesRegex(ValueError, "actual hard links"): fixture.replay()

    def test_stale_new_bytes_are_frozen(self):
        fixture = Fixture(); path=fixture.work+"/observations/stale-after/0.bin"
        fixture.payload[path]=b"fix"; fixture.refresh()
        with self.assertRaisesRegex(ValueError, "artifact identity|source bytes"): fixture.replay()

    def test_exact_cli_error_is_not_a_substring_check(self):
        fixture = Fixture(); fixture.payload[fixture.work+"/commands/cli-readonly/stderr.bin"]=b"source changed\n"; fixture.refresh()
        with self.assertRaisesRegex(ValueError, "original output"): fixture.replay()

    def test_changed_command_status_is_rejected_after_resigning(self):
        fixture = Fixture(); next(r for r in fixture.evidence["commands"] if r["id"]=="stale-replace")["command"]["exit_code"]=0; fixture.refresh()
        with self.assertRaisesRegex(ValueError, "invocation/status"): fixture.replay()

    def test_missing_file_inventory_entry_is_rejected(self):
        fixture = Fixture(); fixture.evidence["files"].pop(); fixture.refresh()
        with self.assertRaisesRegex(ValueError, "exact saved file inventory"): fixture.replay()

    def test_duplicate_command_rejected(self):
        fixture = Fixture(); fixture.evidence["commands"].append(copy.deepcopy(fixture.evidence["commands"][0])); fixture.refresh()
        with self.assertRaisesRegex(ValueError, "duplicate command"): fixture.replay()

    def test_unqualified_empty_inventory_rejected(self):
        with self.assertRaisesRegex(ValueError, "producer inventory"):
            gate.replay_snapshot_evidence({"producers":{},"snapshot_evidence":{}},lambda p:b"")

    def test_platform_cannot_drop_unix_assertions(self):
        fixture=Fixture();fixture.evidence["platform"]={"system":"Windows","os_name":"nt"};fixture.refresh()
        with self.assertRaisesRegex(ValueError,"saved platform"):fixture.replay()

    def test_original_text_disposition_remains_explicit(self):
        fixture=Fixture();fixture.evidence["original_text_disposition"]={"classification":"fully-replayed"};fixture.refresh()
        with self.assertRaisesRegex(ValueError,"original provenance"):fixture.replay()


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Original fix.rs publication assertions with persistent, purely replayable evidence."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import stat

import csv_support as support
import selfhost_driver as driver
import producer_equivalence

EXCERPT = driver.ROOT / "tools/ci/rust-retirement-originals/source-units/fix.tests.txt"
EXCERPT_SHA256 = "cffc45e57ada59e8c4a1fe3a41f68127099634efa3ef73ddd2395bf34b40b4b8"
FIXTURE = driver.ROOT / "selfhost/tests/fix89/snapshot.yv"
FIXTURE_SHA256 = "45e9b03be815f33d88a4ec4160bc3ca01935aed6d28c6d0e1be8634aa15486bd"
PDB_MAGIC = b"Microsoft C/C++ MSF 7.00\r\n\x1aDS\0\0\0"
REVISION = "82ed3252026e240abb584697727308b5bb95c954"
PUBLICATION_ERROR = b"source changed, is read-only or linked, or could not be replaced\n"
CLI_SOURCE = b"fn main() { let unused = 7 }\n"
TEXT_DISPOSITION = {
    "original_assertion": 'replace_snapshot(...).unwrap_err().contains("source changed")',
    "classification": "historical-private-error-text",
    "reason": "The public fs.replaceChecked API returns Io; the real helper returns exit 4 without inventing an error string.",
    "retained": ["stale publication is rejected", "new bytes remain unchanged", "the complete directory still contains one file"],
    "separate_cli_control": "read-only and hard-link publication use the actual CLI error text; they are not stale-text controls",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def normal(path):
    return str(path).replace("\\", "/")


def binary_kind(data):
    if data.startswith(b"MZ"):
        return "Windows"
    if data.startswith(b"\x7fELF"):
        return "Linux"
    if data[:4] in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
        return "Darwin"
    raise ValueError("snapshot native binary format")


def original_suite(compiler, root, label):
    compiler, root = compiler.resolve(), root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    inputs, binaries = root / "inputs", root / "binaries"
    inputs.mkdir(); binaries.mkdir()
    row = {"schema": "yavo-fix-snapshot-evidence/1", "producer": label,
           "compiler": support.identity(compiler), "work": str(root),
           "platform": {"system": platform.system(), "os_name": os.name},
           "origin_revision": REVISION, "origin_file": "compiler/src/fix.rs",
           "original_text_disposition": TEXT_DISPOSITION, "inputs": {}, "commands": [], "observations": {}}
    for name, data in (("snapshot.yv", FIXTURE.read_bytes()), ("fix.tests.txt", EXCERPT.read_bytes()),
                       ("old", b"old"), ("new", b"new"), ("fix", b"fix"), ("bad", b"bad"),
                       ("cli-original.yv", CLI_SOURCE)):
        path = inputs / name
        path.write_bytes(data)
        row["inputs"][name] = support.identity(path)
    require(row["inputs"]["snapshot.yv"]["sha256"] == FIXTURE_SHA256
            and row["inputs"]["fix.tests.txt"]["sha256"] == EXCERPT_SHA256, "frozen original source bytes")

    def command(name, args, cwd, code, *, build=False):
        env = {"YAVO_ALLOC_CHECK": "1"}
        if build:
            env.update(YAVO_NO_CACHE="1", YAVO_NO_PCH="1", YAVO_CC="",
                       ZIG_GLOBAL_CACHE_DIR=str(root / "empty-caches/global"),
                       ZIG_LOCAL_CACHE_DIR=str(root / "empty-caches/local"))
        record, out, err = support.execute(args, root / "commands" / name, cwd, os.environ,
                                            env, 300 if build else 30)
        row["commands"].append({"id": name, "command": record})
        require(record["exit_code"] == code and record["timed_out"] is False and record["launch_error"] is None,
                "snapshot command " + name)
        return out, err

    def observe(name, directory):
        folder = root / "observations" / name
        folder.mkdir(parents=True)
        entries = {}
        for path in sorted(directory.iterdir()):
            info = path.lstat()
            item = {"mode": stat.S_IMODE(info.st_mode), "device": info.st_dev, "inode": info.st_ino,
                    "links": info.st_nlink, "mtime_ns": info.st_mtime_ns, "size": info.st_size}
            if path.is_symlink():
                item.update(kind="symlink", target=os.readlink(path))
            else:
                require(path.is_file(), "unexpected snapshot directory member")
                copy = folder / (str(len(entries)) + ".bin")
                copy.write_bytes(path.read_bytes())
                item.update(kind="file", content=support.identity(copy))
            entries[path.name] = item
        state = folder / "state.json"
        driver.save(state, {"directory": str(directory), "entries": entries})
        row["observations"][name] = support.identity(state)

    helper = binaries / ("snapshot.exe" if os.name == "nt" else "snapshot")
    emitted = binaries / "snapshot.c"
    out, err = command("build", [compiler, "build", inputs / "snapshot.yv", "--emit-c", emitted, "-o", helper], root, 0, build=True)
    require(out == err == b"", "snapshot helper build streams")
    row.update(helper=support.identity(helper), generated_c=support.identity(emitted))

    def stamp(name, target, code=0):
        out, err = command(name, [helper, "stamp", target], target.parent, code)
        require(err == b"" and (bool(out) if code == 0 else out == b""), "snapshot stamp streams " + name)
        return out.decode("utf-8")

    def replace(name, target, token, before, after, code=4):
        out, err = command(name, [helper, "replace", target, token, inputs / before, inputs / after], target.parent, code)
        require(out == err == b"", "snapshot replace streams " + name)

    stale = root / "cases/stale"
    stale.mkdir(parents=True)
    target = stale / "source.yv"
    target.write_bytes(b"old"); observe("stale-old", stale)
    token = stamp("stale-stamp", target)
    target.write_bytes(b"new"); observe("stale-new", stale)
    replace("stale-replace", target, token, "old", "fix")
    require(target.read_bytes() == b"new" and list(stale.iterdir()) == [target], "original stale file and complete directory")
    observe("stale-after", stale)
    if os.name == "posix":
        directory = root / "cases/permissions"
        directory.mkdir()
        target = directory / "source.yv"
        target.write_bytes(b"old"); target.chmod(0o640)
        observe("permissions-before", directory)
        token = stamp("permissions-stamp", target)
        replace("permissions-replace", target, token, "old", "new", 0)
        require(stat.S_IMODE(target.stat().st_mode) == 0o640 and list(directory.iterdir()) == [target],
                "original 0640 mode and complete directory")
        observe("permissions-after", directory)
        linked, hard = directory / "linked.yv", directory / "hard.yv"
        linked.symlink_to(target)
        stamp("permissions-symlink", linked, 2); observe("permissions-symlink", directory)
        os.link(target, hard)
        token = stamp("permissions-hard-stamp", target)
        observe("permissions-hard-before", directory)
        replace("permissions-hard-replace", target, token, "new", "bad")
        require(hard.samefile(target) and target.read_bytes() == b"new", "original hard link refusal")
        observe("permissions-hard-after", directory)
        hard.unlink(); target.chmod(0o444)
        token = stamp("permissions-readonly-stamp", target)
        observe("permissions-readonly-before", directory)
        replace("permissions-readonly-replace", target, token, "new", "bad")
        require(target.read_bytes() == b"new", "original 0444 source remains unchanged")
        observe("permissions-readonly-after", directory)
        # The link is an actual test object. Its saved observation is ordinary JSON;
        # remove the live link before packaging, without changing historical observations.
        linked.unlink(); target.chmod(0o640)
    cli = root / "cases/cli"
    cli.mkdir()
    target = cli / "source.yv"
    target.write_bytes(CLI_SOURCE); target.chmod(0o444)
    observe("cli-readonly-before", cli)
    out, err = command("cli-readonly", [compiler, "fix", target, "--json"], cli, 4)
    require(out == b"" and err == PUBLICATION_ERROR and target.read_bytes() == CLI_SOURCE,
            "actual CLI read-only publication error")
    observe("cli-readonly-after", cli)
    target.chmod(0o640 if os.name == "posix" else stat.S_IREAD | stat.S_IWRITE)
    if os.name == "posix":
        alias = cli / "hard.yv"
        os.link(target, alias)
        observe("cli-hard-before", cli)
        out, err = command("cli-hard", [compiler, "fix", target, "--json"], cli, 4)
        require(out == b"" and err == PUBLICATION_ERROR and target.read_bytes() == CLI_SOURCE
                and alias.samefile(target), "actual CLI hard-link publication error")
        observe("cli-hard-after", cli)
        alias.unlink()
    row["files"] = [support.identity(p) for p in sorted(root.rglob("*"))
                    if p.is_file() and "empty-caches" not in p.relative_to(root).parts]
    driver.save(root / "evidence.json", row)
    return row


def replay_snapshot_evidence(receipt, read_bytes=None):
    """Pure original-assertion replay; the caller may resolve paths inside an archive."""
    read_bytes = read_bytes or (lambda path: Path(path).read_bytes())
    controls = receipt["snapshot_evidence"]
    if receipt.get("schema") == "yavo-selfhost-fix/2":
        actual = producer_equivalence.validate(receipt, read_bytes)
        require(set(controls) == set(actual), "snapshot Core producer inventory")
    else:
        require(set(controls) == set(receipt["producers"])
                and (set(controls) == {"stage1", "stage2"} or set(controls) == {"candidate"}),
                "snapshot producer inventory")
    outcomes = {}

    def read(item):
        data = read_bytes(item["path"])
        require(type(item["bytes"]) is int and item["bytes"] == len(data)
                and item["sha256"] == hashlib.sha256(data).hexdigest(), "snapshot artifact identity")
        return data

    for role, evidence in controls.items():
        require(evidence["schema"] == "yavo-fix-snapshot-evidence/1" and evidence["producer"] == role
                and evidence["compiler"] == receipt["producers"][role]
                and evidence["origin_revision"] == REVISION and evidence["origin_file"] == "compiler/src/fix.rs"
                and evidence["original_text_disposition"] == TEXT_DISPOSITION, "snapshot original provenance")
        system = binary_kind(read(evidence["compiler"]))
        require(evidence["platform"] == {"system": system, "os_name": "nt" if system == "Windows" else "posix"}
                and binary_kind(read(evidence["helper"])) == system, "snapshot saved platform and native binary formats")
        posix = system != "Windows"
        work = normal(evidence["work"])
        inputs = evidence["inputs"]
        require(set(inputs) == {"snapshot.yv", "fix.tests.txt", "old", "new", "fix", "bad", "cli-original.yv"},
                "snapshot complete original inputs")
        for name, item in inputs.items():
            require(normal(item["path"]) == work + "/inputs/" + name, "snapshot input path")
            read(item)
        require(inputs["snapshot.yv"]["sha256"] == FIXTURE_SHA256 and inputs["fix.tests.txt"]["sha256"] == EXCERPT_SHA256,
                "snapshot immutable test and helper bytes")
        for name, data in (("old", b"old"), ("new", b"new"), ("fix", b"fix"), ("bad", b"bad"), ("cli-original.yv", CLI_SOURCE)):
            require(read(inputs[name]) == data, "snapshot original byte vector")
        helper_path = work + "/binaries/snapshot" + (".exe" if system == "Windows" else "")
        require(normal(evidence["helper"]["path"]) == helper_path
                and normal(evidence["generated_c"]["path"]) == work + "/binaries/snapshot.c",
                "snapshot exact helper product paths")
        read(evidence["generated_c"])
        required_files = {normal(item["path"]) for item in inputs.values()}
        required_files.update(normal(evidence[key]["path"]) for key in ("helper", "generated_c"))
        debug_symbols = str(PurePosixPath(helper_path).with_suffix(".pdb")) if not posix else None
        if debug_symbols is not None:
            required_files.add(debug_symbols)
        records = {row["id"]: row["command"] for row in evidence["commands"]}
        require(len(records) == len(evidence["commands"]), "snapshot duplicate command")
        used, observed = set(), set()
        helper, compiler = evidence["helper"]["path"], evidence["compiler"]["path"]
        inp = lambda name: inputs[name]["path"]

        def command(name, args, code, cwd, stdout=b"", stderr=b"", build=False):
            require(name not in used and name in records, "snapshot missing/repeated command " + name)
            used.add(name)
            record = records[name]
            folder = work + "/commands/" + name
            required_files.update(folder + "/" + leaf for leaf in ("command.json", "stdout.bin", "stderr.bin"))
            require(normal(record["stdout"]["path"]) == folder + "/stdout.bin"
                    and normal(record["stderr"]["path"]) == folder + "/stderr.bin"
                    and json.loads(read_bytes(folder + "/command.json")) == record, "snapshot raw command mirror")
            require([normal(x) for x in record["argv"]] == [normal(x) for x in args]
                    and normal(record["cwd"]) == normal(cwd) and record["timeout_seconds"] == (300 if build else 30)
                    and type(record["exit_code"]) is int and record["exit_code"] == code
                    and record["timed_out"] is False and record["launch_error"] is None
                    and record["stdin"] == {"kind": "devnull"}, "snapshot invocation/status " + name)
            wanted_env = {"YAVO_ALLOC_CHECK": "1"}
            if build:
                wanted_env.update(YAVO_NO_CACHE="1", YAVO_NO_PCH="1", YAVO_CC="",
                                  ZIG_GLOBAL_CACHE_DIR=work + "/empty-caches/global", ZIG_LOCAL_CACHE_DIR=work + "/empty-caches/local")
            require({k: normal(v) for k, v in record["environment"].items()} == wanted_env, "snapshot actual environment")
            tree = record["process_tree"]
            require(tree["complete"] is True, "snapshot command tree completed")
            if posix:
                require(tree["kind"] == "posix-session-process-group" and tree["leader_pid_reserved_until_cleanup"] is True
                        and all(item["state"][:1] in ("Z", "X") for item in tree["after_cleanup"]), "snapshot POSIX group cleanup")
            else:
                require(tree["kind"] == "win32-job" and tree["created_suspended"] is True
                        and tree["attached_before_resume"] is True and tree["breakaway_allowed"] is False
                        and tree["kill_on_job_close"] is True and tree["after_cleanup"]["active_processes"] == 0,
                        "snapshot Windows Job cleanup")
            out, err = read(record["stdout"]), read(record["stderr"])
            require((stdout is None or out == stdout) and err == stderr, "snapshot original output " + name)
            return out

        def stamp(name, target, code=0):
            out = command(name, [helper, "stamp", target], code, normal(target).rsplit("/", 1)[0],
                          stdout=None if code == 0 else b"")
            require(code != 0 or 0 < len(out) < 4096, "snapshot actual saved stamp")
            return out.decode("utf-8")

        def replace(name, target, token, before, after, code=4):
            command(name, [helper, "replace", target, token, inp(before), inp(after)], code,
                    normal(target).rsplit("/", 1)[0])

        def state(name, directory, expected):
            require(name not in observed and name in evidence["observations"], "snapshot missing observation " + name)
            observed.add(name)
            item = evidence["observations"][name]
            required_files.add(normal(item["path"]))
            require(normal(item["path"]) == work + "/observations/" + name + "/state.json", "snapshot observation path")
            value = json.loads(read(item))
            require(set(value) == {"directory", "entries"} and normal(value["directory"]) == directory
                    and set(value["entries"]) == set(expected), "snapshot complete directory membership " + name)
            for filename, wanted in expected.items():
                item = value["entries"][filename]
                require(type(item["mode"]) is int and 0 <= item["mode"] <= 0o7777
                        and all(type(item[key]) is int and item[key] >= 0 for key in ("device", "inode", "links", "size", "mtime_ns")),
                        "snapshot actual stat observation")
                if isinstance(wanted, bytes):
                    required_files.add(normal(item["content"]["path"]))
                    require(item["kind"] == "file" and read(item["content"]) == wanted and item["size"] == len(wanted)
                            and normal(item["content"]["path"]).startswith(work + "/observations/" + name + "/"),
                            "snapshot actual source bytes")
                else:
                    require(item["kind"] == "symlink" and normal(item["target"]) == wanted, "snapshot actual symbolic link")
            return value["entries"]

        command("build", [compiler, "build", inp("snapshot.yv"), "--emit-c", evidence["generated_c"]["path"], "-o", helper],
                0, work, build=True)
        stale = work + "/cases/stale"; target = stale + "/source.yv"
        state("stale-old", stale, {"source.yv": b"old"})
        token = stamp("stale-stamp", target)
        state("stale-new", stale, {"source.yv": b"new"})
        replace("stale-replace", target, token, "old", "fix")
        state("stale-after", stale, {"source.yv": b"new"})
        if posix:
            directory = work + "/cases/permissions"; target = directory + "/source.yv"
            before = state("permissions-before", directory, {"source.yv": b"old"})
            token = stamp("permissions-stamp", target)
            replace("permissions-replace", target, token, "old", "new", 0)
            after = state("permissions-after", directory, {"source.yv": b"new"})
            require(before["source.yv"]["mode"] == after["source.yv"]["mode"] == 0o640, "original exact 0640 mode")
            linked = {"source.yv": b"new", "linked.yv": target}
            stamp("permissions-symlink", directory + "/linked.yv", 2)
            state("permissions-symlink", directory, linked)
            token = stamp("permissions-hard-stamp", target)
            hard = {**linked, "hard.yv": b"new"}
            before = state("permissions-hard-before", directory, hard)
            replace("permissions-hard-replace", target, token, "new", "bad")
            after = state("permissions-hard-after", directory, hard)
            for value in (before, after):
                a, b = value["source.yv"], value["hard.yv"]
                require((a["device"], a["inode"], a["links"]) == (b["device"], b["inode"], 2), "original actual hard links")
            token = stamp("permissions-readonly-stamp", target)
            before = state("permissions-readonly-before", directory, linked)
            replace("permissions-readonly-replace", target, token, "new", "bad")
            after = state("permissions-readonly-after", directory, linked)
            require(before["source.yv"]["mode"] == after["source.yv"]["mode"] == 0o444, "original exact 0444 mode")
        cli = work + "/cases/cli"; target = cli + "/source.yv"
        before = state("cli-readonly-before", cli, {"source.yv": CLI_SOURCE})
        command("cli-readonly", [compiler, "fix", target, "--json"], 4, cli, stderr=PUBLICATION_ERROR)
        after = state("cli-readonly-after", cli, {"source.yv": CLI_SOURCE})
        require(before["source.yv"]["mode"] & 0o222 == after["source.yv"]["mode"] & 0o222 == 0, "CLI actual read-only precondition")
        if posix:
            before = state("cli-hard-before", cli, {"source.yv": CLI_SOURCE, "hard.yv": CLI_SOURCE})
            command("cli-hard", [compiler, "fix", target, "--json"], 4, cli, stderr=PUBLICATION_ERROR)
            after = state("cli-hard-after", cli, {"source.yv": CLI_SOURCE, "hard.yv": CLI_SOURCE})
            for value in (before, after):
                a, b = value["source.yv"], value["hard.yv"]
                require((a["device"], a["inode"], a["links"]) == (b["device"], b["inode"], 2), "CLI actual hard-link precondition")
        require(used == set(records) and observed == set(evidence["observations"]), "snapshot complete command/observation inventory")
        files = {normal(item["path"]): item for item in evidence["files"]}
        require(len(files) == len(evidence["files"]) and all(p.startswith(work + "/") and "/../" not in p for p in files),
                "snapshot artifact inventory paths")
        final_files = {work + "/cases/stale/source.yv": b"new", work + "/cases/cli/source.yv": CLI_SOURCE}
        if posix:
            final_files[work + "/cases/permissions/source.yv"] = b"new"
        required_files.update(final_files)
        require(set(files) == required_files, "snapshot exact saved file inventory")
        if debug_symbols is not None:
            require(read(files[debug_symbols]).startswith(PDB_MAGIC), "snapshot Windows Debug PDB header")
        for name, data in final_files.items():
            require(read(files[name]) == data, "snapshot final source remains unchanged")
        for item in files.values():
            read(item)
        for name in records:
            require(all(work + "/commands/" + name + "/" + leaf in files for leaf in ("command.json", "stdout.bin", "stderr.bin")),
                    "snapshot raw artifact inventory")
        require(json.loads(read_bytes(work + "/evidence.json")) == evidence, "snapshot persistent evidence mirror")
        outcomes[role] = {"platform": system, "commands": len(used), "observations": len(observed), "files": len(files),
                          "original_runtime_tests": 2 if posix else 1, "fully_replayed_original_assertions": 8 if posix else 2,
                          "original_assertions_with_text_disposition": 1, "native_binary_sha256": evidence["helper"]["sha256"],
                          "compiler_sha256": evidence["compiler"]["sha256"]}
    return {"schema": "yavo-fix-snapshot-verification/1", "status": "passed", "producers": outcomes,
            "counts": {"producers": len(outcomes), "commands": sum(r["commands"] for r in outcomes.values()),
                       "observations": sum(r["observations"] for r in outcomes.values()),
                       "fully_replayed_original_assertion_evaluations": sum(r["fully_replayed_original_assertions"] for r in outcomes.values()),
                       "original_assertions_with_text_disposition": len(outcomes)},
            "predicates": ["exact old/new/fix stale-publication sequence", "complete directory membership and raw file contents",
                           "platform-conditional original 0640/0444 modes and symlink/hard-link rejection",
                           "separate actual CLI publication error bytes", "raw command, stream, input, generated C and binary identities"]}

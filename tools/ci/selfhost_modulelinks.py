#!/usr/bin/env python3
"""Check final-entry symlink metadata and original module-alias refusal, with byte replay."""
from __future__ import annotations

import argparse
import errno
import json
import os
from pathlib import Path
import shutil
import stat
import tarfile
import tempfile
import sys

import core_environment
import module_originals
import filesystem_retirement
import csv_support as support
import selfhost_driver as driver
import test_summary_receipt as packaging

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "selfhost/tests/modulelinks104"
MANIFEST_SHA256 = "b45cf4567df0e8031dcc0b17f69ecfd51ac9f506e9ca4e3b70a18aeda6beb353"
SCHEMA = "yavo-module-links-acceptance/1"
PANIC_SOURCES = {"main.yv": b"use lib\nfn main() { lib.fail() }\n",
                 "lib.yv": b'pub fn fail() {\n    assert(false, "from module")\n}\n'}


def require(ok, message):
    if not ok:
        raise ValueError("module link evidence: " + str(message))


def contract():
    raw = (FIXTURES / "manifest.json").read_bytes()
    require(support.sha(raw) == MANIFEST_SHA256, "frozen contract identity")
    value = json.loads(raw)
    require(set(value["files"]) == {"primitive.yv", "primitive.c", "main.yv", "real.yv"}, "source inventory")
    for name, expected in value["files"].items():
        data = (FIXTURES / name).read_bytes()
        require(expected == {"bytes": len(data), "sha256": support.sha(data)}, "source identity " + name)
    return value


def qualify(bootstrap, development):
    env = core_environment.inspect(ROOT, os.environ, require_source_free=True)
    bound = {str(p.resolve()): support.digest(p) for p in [
        Path(__file__), FIXTURES / "manifest.json", *sorted(FIXTURES.glob("*.yv")), FIXTURES / "primitive.c",
        ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock",
        ROOT / "tools/ci/selfhost_driver.py", ROOT / "tools/ci/full_fixture_receipt.py",
        ROOT / "tools/ci/csv_support.py", ROOT / "tools/ci/windows_support.py",
        ROOT / "tools/ci/core_environment.py", ROOT / "tools/ci/package_test_summary.py",
        ROOT / "tools/ci/test_summary_receipt.py", ROOT / "tools/ci/test_summary.py"]}
    for path in [*module_originals.inputs(), *filesystem_retirement.dependency_paths()]:
        driver.bind(bound, path)
    if development:
        stages = [("development", development.resolve())]
        upstream = {"formal_acceptance": False, "qualification": "unqualified-development"}
    else:
        require(bootstrap is not None, "full-fixtures bootstrap required")
        stages, proof = driver.bootstrap_drivers(bootstrap.resolve(), bound)
        require(proof["reference_mode"] == "frozen-fixtures" and "full_fixtures" in proof, "complete fixture qualification")
        upstream = {"formal_acceptance": True, "qualification": "full-fixtures", "bootstrap": proof}
    for _, compiler in stages:
        driver.bind(bound, compiler)
    zig, version, archive = support.locked_zig()
    driver.bind(bound, zig)
    if not development:
        require(str(zig) == upstream["bootstrap"]["zig"]["path"]
                and support.digest(zig) == upstream["bootstrap"]["zig"]["sha256"], "qualified locked Zig")
    return stages, upstream, env, bound, zig, version, archive


class Runner:
    def __init__(self, work, report, replay):
        self.work, self.report, self.replay = work, report, replay
        self.seen = []
        self.by_id = {r["id"]: r["command"] for r in report.get("commands", [])}
        require(len(self.by_id) == len(report.get("commands", [])), "duplicate recorded command")
        if not replay:
            report["commands"], report["artifacts"] = [], {}
        self.artifacts = set()

    def command(self, label, argv, cwd, env, *, code=0, stdout=b"", stderr=b"", timeout=300):
        require(label not in self.seen, "duplicate command " + label)
        self.seen.append(label)
        directory = self.work / "commands" / label
        if self.replay:
            row = self.by_id[label]
            require(row == json.loads((directory / "command.json").read_bytes()), label + " raw command")
            require(row["argv"] == list(map(str, argv)) and row["cwd"] == str(cwd)
                    and row["environment"] == env and row["stdin"] == {"kind": "devnull"}, label + " invocation")
            for stream in ("stdout", "stderr"):
                require(row[stream] == support.identity(directory / (stream + ".bin")), label + " raw " + stream)
            out, err = (directory / "stdout.bin").read_bytes(), (directory / "stderr.bin").read_bytes()
        else:
            row, out, err = support.execute(argv, directory, cwd, os.environ, env, timeout)
            self.report["commands"].append({"id": label, "command": row})
        filesystem_retirement.command_evidence(row, directory, directory, argv, cwd, env, code, sys.platform,
                                               timeout=timeout, root=self.work)
        require(type(row["exit_code"]) is int and row["exit_code"] == code
                and row["timed_out"] is False and row["launch_error"] is None, label + " completion")
        require((stdout is None or out == stdout) and (stderr is None or err == stderr), label + " raw stream oracle")
        return row, out, err

    def artifact(self, label, path):
        require(path.is_file() and not path.is_symlink(), "regular artifact " + label)
        self.artifacts.add(label)
        value = support.identity(path)
        if self.replay:
            require(self.report["artifacts"][label] == value, "artifact identity " + label)
        else:
            self.report["artifacts"][label] = value
        return path.read_bytes()

    def finish(self):
        require([r["id"] for r in self.report["commands"]] == self.seen
                and {p.name for p in (self.work / "commands").iterdir()} == set(self.seen), "complete command inventory")
        require(set(self.report["artifacts"]) == self.artifacts, "complete declared artifact inventory")


def node(path):
    info = path.lstat()
    kind = "fifo" if stat.S_ISFIFO(info.st_mode) else "symlink"
    if os.name == "nt" and getattr(info, "st_reparse_tag", None) == 0xA0000003:
        kind = "junction"
    value = {"kind": kind, "mode": info.st_mode, "inode": info.st_ino, "device": info.st_dev,
             "reparse_tag": getattr(info, "st_reparse_tag", None)}
    if kind != "fifo":
        value["target"] = os.readlink(path)
    return value


def setup(work, runner):
    entries = work / "entries"
    (entries / "directory").mkdir(parents=True)
    (entries / "loader").mkdir()
    (entries / "regular").write_bytes(b"regular file\n")
    (entries / "directory/child").write_bytes(b"child file\n")
    for name in ("main.yv", "real.yv"):
        shutil.copyfile(FIXTURES / name, entries / "loader" / name)
    os.link(entries / "regular", entries / "hardlink")
    hardlink = {}
    for name in ("regular", "hardlink"):
        info = (entries / name).stat()
        hardlink[name] = {"device": info.st_dev, "inode": info.st_ino, "links": info.st_nlink}
    special = {}
    unavailable = None
    try:
        (entries / "file-link").symlink_to("regular")
    except OSError as error:
        require(os.name == "nt" and getattr(error, "winerror", None) == 1314, "unexpected symlink creation failure")
        unavailable = {"winerror": 1314, "reason": "Windows process lacks symbolic-link creation privilege"}
    else:
        for path, destination, directory in (("dangling", "absent", False), ("directory-link", "directory", True),
                                              ("loader/alias.yv", "real.yv", False)):
            (entries / path).symlink_to(destination, target_is_directory=directory)
        special.update({name: node(entries / name) for name in ("file-link", "dangling", "directory-link", "loader/alias.yv")})
    if os.name == "posix":
        os.mkfifo(entries / "fifo")
        special["fifo"] = node(entries / "fifo")
    else:
        junction = entries / "junction"
        runner.command("create-junction", ["cmd.exe", "/c", "mklink", "/J", junction, entries / "directory"],
                       entries, {}, stdout=None)
        special["junction"] = node(junction)
        require(special["junction"]["reparse_tag"] == 0xA0000003, "actual Windows mount-point reparse tag")
    return {"special_entries": special, "symlink_unavailable": unavailable, "hardlink": hardlink}


def cases(layout):
    result = [("regular", False, 0), ("directory", False, 0), ("hardlink", False, 0),
              ("absent", False, 2), ("--invalid-path", False, 3)]
    if layout["symlink_unavailable"] is None:
        result += [("file-link", True, 0), ("dangling", True, 0), ("directory-link", True, 0),
                   ("directory-link/child", False, 0)]
    if os.name == "posix":
        require(layout["symlink_unavailable"] is None, "POSIX symbolic-link controls are mandatory")
        result += [("fifo", False, 0)]
    else:
        require(layout["symlink_unavailable"] is None or layout["symlink_unavailable"] ==
                {"winerror": 1314, "reason": "Windows process lacks symbolic-link creation privilege"}, "Windows capability boundary")
        result += [("junction", False, 0), ("junction/child", False, 0)]
    expected = {"fifo"} if os.name == "posix" else {"junction"}
    if layout["symlink_unavailable"] is None:
        expected.update(["file-link", "dangling", "directory-link", "loader/alias.yv"])
    require(set(layout["special_entries"]) == expected, "exact special-entry inventory")
    hardlink = layout["hardlink"]
    require(set(hardlink) == {"regular", "hardlink"} and hardlink["regular"] == hardlink["hardlink"]
            and hardlink["regular"]["links"] >= 2, "observed hard-link inode identity")
    for name, wanted in (("file-link", "regular"), ("dangling", "absent"), ("directory-link", "directory"),
                         ("loader/alias.yv", "real.yv")):
        if name in expected:
            item = layout["special_entries"][name]
            require(item["kind"] == "symlink" and item["target"] == wanted
                    and (stat.S_ISLNK(item["mode"]) if os.name == "posix" else item["reparse_tag"] == 0xA000000C),
                    "actual symbolic-link entry " + name)
    return result


def preserve_layout(work, layout, runner):
    archive = work / "special-entries.tar"
    if not runner.replay:
        with tarfile.open(archive, "w", format=tarfile.PAX_FORMAT) as container:
            for name in sorted([*layout["special_entries"], "hardlink"]):
                if name == "hardlink":
                    require((work / "entries/hardlink").samefile(work / "entries/regular"), "hard link changed during executions")
                    item = tarfile.TarInfo(name)
                    item.type, item.linkname = tarfile.LNKTYPE, "regular"
                    container.addfile(item)
                    continue
                observed = layout["special_entries"][name]
                path = work / "entries" / name
                require(node(path) == observed, "link or FIFO changed during actual executions")
                item = tarfile.TarInfo(name)
                item.mode = stat.S_IMODE(observed["mode"])
                if observed["kind"] == "fifo":
                    item.type = tarfile.FIFOTYPE
                else:
                    item.type, item.linkname = tarfile.SYMTYPE, observed["target"]
                container.addfile(item)
        for name in layout["special_entries"]:
            path = work / "entries" / name
            if os.name == "nt" and (name in ("junction", "directory-link")):
                path.rmdir()
            else:
                path.unlink()
        hardlink = work / "entries/hardlink"
        data = hardlink.read_bytes()
        hardlink.unlink()
        hardlink.write_bytes(data)
    runner.artifact("special-entry-witness", archive)
    with tarfile.open(archive) as container:
        members = container.getmembers()
        require([m.name for m in members] == sorted([*layout["special_entries"], "hardlink"]), "special-entry witness inventory")
        for item in members:
            if item.name == "hardlink":
                require(item.islnk() and item.linkname == "regular", "hard-link witness")
                continue
            observed = layout["special_entries"][item.name]
            require(item.mode == stat.S_IMODE(observed["mode"])
                    and (item.isfifo() if observed["kind"] == "fifo" else item.issym() and item.linkname == observed["target"]),
                    "preserved original link/FIFO witness")


def exercise(work, report, stages, zig, runner):
    entries, source_dir = work / "entries", work / "sources"
    if not runner.replay:
        source_dir.mkdir()
        for name in ("primitive.yv", "primitive.c"):
            shutil.copyfile(FIXTURES / name, source_dir / name)
        shutil.copyfile(ROOT / "compiler/runtime/yavo_rt.h", source_dir / "yavo_rt.h")
        (source_dir / "module-panic").mkdir()
        for name, data in PANIC_SOURCES.items():
            (source_dir / "module-panic" / name).write_bytes(data)
        report["layout"] = setup(work, runner)
    elif os.name == "nt":
        runner.command("create-junction", ["cmd.exe", "/c", "mklink", "/J", entries / "junction", entries / "directory"],
                       entries, {}, stdout=None)
    layout = report["layout"]
    scenarios = cases(layout)
    for name in ("primitive.yv", "primitive.c"):
        require(runner.artifact("source-" + name, source_dir / name) == (FIXTURES / name).read_bytes(), "probe source copy")
    require(runner.artifact("compiled-runtime", source_dir / "yavo_rt.h") == (ROOT / "compiler/runtime/yavo_rt.h").read_bytes(),
            "actual compiled runtime bytes")
    for name, original in (("loader/main.yv", FIXTURES / "main.yv"), ("loader/real.yv", FIXTURES / "real.yv")):
        require(runner.artifact(name, entries / name) == original.read_bytes(), "historical module source bytes")
    for name, data in PANIC_SOURCES.items():
        require(runner.artifact("module-panic/" + name, source_dir / "module-panic" / name) == data,
                "original imported-panic source bytes")
    for name, wanted in (("regular", b"regular file\n"), ("hardlink", b"regular file\n"), ("directory/child", b"child file\n")):
        require(runner.artifact(name, entries / name) == wanted, "regular entry bytes")
    if not runner.replay:
        require((entries / "regular").samefile(entries / "hardlink"), "actual hard-link control")
    env = {"YAVO_HOME": str(zig.parents[2]), "YAVO_CC": "", "YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1",
           "YAVO_NO_PCH": "1", "ZIG_GLOBAL_CACHE_DIR": str(work / "empty-caches/global"),
           "ZIG_LOCAL_CACHE_DIR": str(work / "empty-caches/local")}
    for producer, compiler in [("native-c", zig), *stages]:
        for mode in ("debug", "release"):
            label = producer + "-" + mode
            executable = work / (label + driver.EXE)
            if producer == "native-c":
                argv = [zig, "cc", "-std=c17", "-O0" if mode == "debug" else "-O2", "-DYV_ALLOC_CHECK=1",
                        "-I", source_dir, source_dir / "primitive.c", "-o", executable]
            else:
                emitted = work / (label + ".c")
                argv = [compiler, "build", source_dir / "primitive.yv", "-o", executable, "--emit-c", emitted]
                if mode == "release":
                    argv.append("--release")
            runner.command(label + "-build", argv, work, env)
            runner.artifact(label + "-binary", executable)
            if producer != "native-c":
                runner.artifact(label + "-generated-c", emitted)
            for index, (path, value, status) in enumerate(scenarios):
                if producer == "native-c":
                    stdout = f"{status} {int(value)} {errno.ENOENT if status == 2 else 0}\n".encode()
                    code = 0
                else:
                    stdout = (("true\n" if value else "false\n") if status == 0 else
                              f"Io(code: {errno.ENOENT})\n" if status == 2 else "InvalidPath\n").encode()
                    code = 0 if status == 0 else 7
                runner.command(label + "-case-" + str(index), [executable, path], entries, env,
                               code=code, stdout=stdout, timeout=20)
        if producer != "native-c" and layout["symlink_unavailable"] is None:
            _, out, _ = runner.command(producer + "-module-refusal", [compiler, "check", "main.yv", "--json"],
                                       entries / "loader", {"PATH": ""}, code=1, stdout=None)
            doc = json.loads(out)
            require(doc["schema"] == "yavo-diagnostics/p0" and doc["error_count"] == 1
                    and [d["code"] for d in doc["diagnostics"]] == ["U0001"]
                    and doc["source_sha256"] == support.digest(FIXTURES / "main.yv")
                    and len(doc["sources"]) == 1, "symlink refusal before reading or snapshotting dependency")
        if producer != "native-c":
            panic_source = source_dir / "module-panic/main.yv"
            expected_path = (source_dir / "module-panic/lib.yv").as_posix()
            panic_stderr = ("yavo panic [P-ASSERT] at " + expected_path + ":2:5: from module\n").encode()
            for mode in ("debug", "release"):
                label = producer + "-module-panic-" + mode
                executable, emitted = work / (label + driver.EXE), work / (label + ".c")
                argv = [compiler, "build", panic_source.as_posix(), "-o", executable, "--emit-c", emitted]
                if mode == "release":
                    argv.append("--release")
                runner.command(label + "-build", argv, work, env)
                runner.artifact(label + "-binary", executable)
                runner.artifact(label + "-generated-c", emitted)
                runner.command(label + "-run", [executable], work, env, code=101, stderr=panic_stderr, timeout=20)
    preserve_layout(work, layout, runner)
    original_modules = module_originals.exercise(work, report, stages, zig, runner, driver.EXE)
    runner.finish()
    return {"original_modules": original_modules, "primitive_cases_per_binary": len(scenarios), "native_c_builds": 2,
            "selfhost_builds": len(stages) * 2, "primitive_runs": (len(stages) + 1) * 2 * len(scenarios),
            "module_refusals": len(stages) if layout["symlink_unavailable"] is None else 0,
            "imported_panic_builds": len(stages) * 2, "imported_panic_runs": len(stages) * 2,
            "raw_commands": len(runner.seen), "windows_symlink_unavailable": layout["symlink_unavailable"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    producer = parser.add_mutually_exclusive_group(required=True)
    producer.add_argument("--bootstrap-output", type=Path)
    producer.add_argument("--development-compiler", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-modulelinks")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {"schema": SCHEMA, "status": "failed"}
    work = None
    try:
        frozen = contract()
        stages, upstream, before, bound, zig, version, archive = qualify(args.bootstrap_output, args.development_compiler)
        mirrors = {"formal_acceptance": upstream["formal_acceptance"], "reference_mode": "frozen-fixtures",
                   "bootstrap": upstream.get("bootstrap")}
        if args.verify:
            require(args.archive is not None, "portable evidence archive required for replay")
            raw = (output / "receipt.json").read_bytes()
            report = json.loads(raw)
            work = Path(report["work"])
            require(work.parent == output and work.name.startswith("attempt-") and work == work.resolve()
                    and (work / "receipt.json").read_bytes() == raw, "current receipt copy")
            require(report["schema"] == SCHEMA and report["contract"] == frozen and report["upstream"] == upstream
                    and report["source_free_before"] == report["source_free_after"] == before
                    and report["bound_inputs"] == bound and report["host"] == driver.host_key(), "qualification and frozen inputs")
            require(all(report[key] == value for key, value in mirrors.items()), "standard upstream binding fields")
            require(report["status"] == ("passed" if upstream["formal_acceptance"] else "development-passed"), "acceptance status")
        else:
            work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
            report.update(work=str(work), host=driver.host_key(), contract=frozen, upstream=upstream,
                          source_free_before=before, bound_inputs=bound)
            report.update(mirrors)
        toolchain = {"executable": support.identity(zig), "version": version, "locked_archive": archive}
        producers = {label: support.identity(compiler) for label, compiler in stages}
        if args.verify:
            require(report["toolchain"] == toolchain and report["producers"] == producers, "actual compiler identities")
        else:
            report.update(toolchain=toolchain, producers=producers)
        counts = exercise(work, report, stages, zig, Runner(work, report, args.verify))
        require(all(support.digest(path) == expected for path, expected in bound.items()), "bound inputs changed")
        if args.verify:
            require(report["counts"] == counts, "case inventory counts")
            package = packaging.verify_package(output, args.archive.resolve(), prefix="selfhost-modulelinks")
            report = {"schema": "yavo-module-links-verification/1", "status": report["status"],
                      "formal": upstream["formal_acceptance"], "reference_mode": report["reference_mode"],
                      "formal_acceptance": upstream["formal_acceptance"], "receipt_sha256": support.sha(raw),
                      "bootstrap_receipt_sha256": upstream.get("bootstrap", {}).get("receipt_sha256"),
                      "counts": counts, "package": package}
        else:
            after = core_environment.inspect(ROOT, os.environ, require_source_free=True)
            require(after == before, "source-free boundary changed")
            report.update(source_free_after=after, counts=counts,
                          status="passed" if upstream["formal_acceptance"] else "development-passed")
    except (OSError, ValueError, KeyError, TypeError) as error:
        report.update(status="failed", error=str(error))
    if args.verify:
        destination = args.archive.resolve().with_suffix(args.archive.suffix + ".verification.json") if args.archive else output / "verification.json"
        support.save(destination, report)
    else:
        if work is not None:
            support.save(work / "receipt.json", report)
        support.save(output / "receipt.json", report)
    print(json.dumps({key: report[key] for key in ("schema", "status", "counts", "error", "receipt_sha256", "bootstrap_receipt_sha256") if key in report}))
    return 0 if report["status"] in ("passed", "development-passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

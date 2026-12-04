#!/usr/bin/env python3
"""Independent native build/run JSON-prefix and raw-process acceptance gate."""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import threading

sys.dont_write_bytecode = True
import csv_support as execution
import selfhost_driver as producers
import selfhost_diagnostics as diagnostics

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "selfhost/tests/driverjson81"
EXE = ".exe" if os.name == "nt" else ""
COUNTS = {"linux": 61, "darwin": 61, "win32": 56}


def load_contract(bound):
    freeze_path = FIXTURES / "freeze.json"
    freeze = json.loads(freeze_path.read_bytes())
    if (freeze.get("schema") != "yavo-driverjson81-frozen-oracle/1"
            or freeze.get("independent_expectations") is not True):
        raise ValueError("unknown independent driver JSON freeze")
    for name, wanted in freeze["sha256"].items():
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT.resolve()) or execution.digest(path) != wanted:
            raise ValueError("frozen driver JSON input changed: " + name)
        producers.bind(bound, path)
    producers.bind(bound, freeze_path)
    manifest = json.loads((FIXTURES / "cases.json").read_bytes())
    cases = manifest["cases"]
    if (manifest.get("schema") != "yavo-driverjson81-cases/1"
            or len(cases) != 61 or len({case["id"] for case in cases}) != len(cases)
            or manifest["case_count"] != len(cases) or freeze["case_count"] != len(cases)
            or manifest["contract_sha256"] != execution.digest(FIXTURES / "CONTRACT.md")):
        raise ValueError("driver JSON case inventory or contract identity changed")
    if dict(Counter(case["kind"] for case in cases)) != manifest["categories"]:
        raise ValueError("driver JSON category inventory changed")
    for host, count in COUNTS.items():
        if (sum(host in case["platforms"] for case in cases) != count
                or manifest["applicable"][host] != count or freeze["applicable"][host] != count):
            raise ValueError("driver JSON platform inventory changed")
    spec = importlib.util.spec_from_file_location("driverjson81_independent_oracle", FIXTURES / "oracle.py")
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    for source in manifest["sources"].values():
        if not oracle.frontend.strict_equal(oracle.frontend.evaluate(source), source["expected"]):
            raise ValueError("source-only expected diagnostic differs: " + source["id"])
        for item in source["files"]:
            path = (oracle.frontend.ROOT / item["fixture"]).resolve()
            if str(path) not in bound:
                raise ValueError("source fixture omitted from freeze: " + item["fixture"])
            oracle.frontend.payload(source, item["path"])
    for case in cases:
        source = manifest["sources"][case["source"]]
        expected = (oracle.document(source) if case["json"] and case["phase"] not in ("usage", "read")
                    else None)
        if not oracle.frontend.strict_equal(expected, case["expected_document"]):
            raise ValueError("case expected document differs from source oracle: " + case["id"])
        bytes.fromhex(case["stdin_hex"])
        bytes.fromhex(case["expected"]["stdout_tail_hex"])
    return manifest, oracle


def oracle_controls(manifest, oracle):
    """Authored good/bad stream controls; no producer process is consulted."""
    case = next(case for case in manifest["cases"] if case["id"] == "raw_child_bytes_exit7")
    source = manifest["sources"][case["source"]]
    document = oracle.document(source)
    encode = lambda doc: json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    prefix = encode(document)
    tail = bytes.fromhex(case["expected"]["stdout_tail_hex"])
    stderr = bytes.fromhex(case["expected"]["stderr"]["hex"])
    result = []

    def control(name, stdout, err=stderr, code=7, accepted=False):
        failures = oracle.check_result(source, case, stdout, err, code)
        result.append({"id": name, "passed": bool(failures) != accepted,
                       "expected_acceptance": accepted, "failures": failures})

    control("valid_prefix_and_binary_tail", prefix + tail, accepted=True)
    for name, mutate in (
            ("wrong_source_hash", lambda doc: doc.update(source_sha256="0" * 64)),
            ("wrong_loaded_hash", lambda doc: doc["sources"][0].update(sha256="0" * 64)),
            ("boolean_count", lambda doc: doc.update(error_count=False)),
            ("extra_document_field", lambda doc: doc.update(unrequested=True)),
            ("extra_source", lambda doc: doc["sources"].append(copy.deepcopy(doc["sources"][0])))):
        changed = copy.deepcopy(document)
        mutate(changed)
        control(name, encode(changed) + tail)
    control("duplicate_json_key", prefix[:-2] + b',"error_count":0}\n' + tail)
    control("invalid_utf8_prefix", prefix.replace(b"selfhost", b"\xff") + tail)
    control("missing_prefix_lf", prefix[:-1] + tail)
    control("crlf_prefix", prefix[:-1] + b"\r\n" + tail)
    control("extra_json_document", prefix + prefix + tail)
    control("changed_binary_tail", prefix + tail[:-1])
    control("changed_binary_stderr", prefix + tail, stderr[:-1])
    control("changed_child_exit", prefix + tail, code=0)
    front = next(case for case in manifest["cases"] if case["id"] == "frontend_lexer_unicode")
    front_source = manifest["sources"][front["source"]]
    altered = oracle.document(front_source)
    altered["diagnostics"][0]["primary"]["end"] += 1
    failures = oracle.check_result(front_source, front, encode(altered), b"", 1)
    result.append({"id": "changed_utf8_byte_range", "passed": bool(failures),
                   "expected_acceptance": False, "failures": failures})
    return result


class PrefixBarrier:
    """Release the controlled backend only after a validated live JSON prefix."""
    def __init__(self, source, directory, stdout_path, oracle):
        self.source, self.directory, self.stdout_path, self.oracle = source, directory, stdout_path, oracle
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._observe, daemon=True)
        self.observed = False
        self.errors = []
        self.prefix_sha256 = None

    def start(self):
        self.thread.start()

    def _observe(self):
        try:
            while not self.stop.is_set():
                if self.stdout_path.is_file():
                    data = self.stdout_path.read_bytes()
                    if b"\n" in data:
                        failures, tail = self.oracle.check_prefix(
                            self.oracle.document(self.source, self.directory), data)
                        if failures or tail:
                            raise ValueError("prefix before backend release: " + repr(failures) + "; tail=" + repr(tail))
                        self.prefix_sha256 = execution.sha(data)
                        (self.directory / "prefix-observed.marker").write_bytes(b"validated JSON prefix plus LF\n")
                        self.observed = True
                        return
                self.stop.wait(0.005)
        except Exception as error:
            self.errors.append(repr(error))

    def finish(self):
        self.stop.set()
        self.thread.join(timeout=1)
        if self.thread.is_alive():
            self.errors.append("prefix observer did not stop")
        if not self.observed:
            self.errors.append("live prefix was not observed before backend release")
        return {"observed_before_backend_release": self.observed,
                "prefix_sha256": self.prefix_sha256, "errors": self.errors}


def materialize(case, source, directory, oracle, probe, version, zig_home, caches, bound):
    directory.mkdir(parents=True)
    identities = []
    for item in source["files"]:
        path = directory / item["path"]
        if not path.resolve().is_relative_to(directory.resolve()):
            raise ValueError("source path escapes isolated case")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(oracle.frontend.payload(source, item["path"]))
        identities.append({"path": item["path"], "bytes": item["bytes"], "sha256": item["sha256"]})
    input_path = oracle.frontend.spelling(source, directory)
    default = Path(source["input"]).name
    if default.endswith(".yv") and default != ".yv":
        default = default[:-3]
    tokens = {"@input": input_path, "@input_dot": str(Path(source["input"]).parent).replace("\\", "/") + "/./" + Path(source["input"]).name,
              "@module": str(Path(source["input"]).parent / "utility.yv").replace("\\", "/"),
              "@default": default + EXE, "@output": "output space 程序" + EXE}
    output_token = case.get("output")
    if output_token is None:
        arguments = case["arguments"]
        if "-o" in arguments and arguments.index("-o") + 1 < len(arguments):
            output_token = arguments[arguments.index("-o") + 1]
        else:
            output_token = "@default" if arguments[0] == "build" else "@output"
    output = directory / tokens.get(output_token, output_token)
    overrides = producers.checked_environment(directory, zig_home, caches)
    setup = case["setup"]
    if setup == "existing_output":
        output.write_bytes(producers.OLD_OUTPUT)
    if setup in ("entry_hardlink", "module_hardlink", "entry_symlink"):
        target = directory / (tokens["@module"] if setup == "module_hardlink" else source["input"])
        if setup == "entry_symlink":
            output.symlink_to(target)
        else:
            os.link(target, output)
    if setup == "missing_temp":
        missing = str(directory / "missing temporary" / "not-created")
        overrides.update(TMPDIR=missing, TEMP=missing, TMP=missing)
    if case["backend"] != "real":
        tool_home = directory / "tool home 后端"
        overrides["YAVO_HOME"] = str(tool_home)
        target = tool_home / "toolchains" / ("zig-" + producers.host_key() + "-" + version) / ("zig" + EXE)
        target.parent.mkdir(parents=True)
        if case["backend"] in ("probe", "trap"):
            shutil.copyfile(probe, target)
            target.chmod(0o700)
            producers.bind(bound, target)
            overrides["YAVO_DRIVER_PROBE_MODE"] = case.get("probe_mode", "failure")
        elif setup == "unexecutable_backend":
            target.write_bytes(b"This is not a native executable.\n")
            target.chmod(0o700)
            producers.bind(bound, target)
    overrides.update(case.get("environment", {}))
    barrier = diagnostics.SnapshotBarrier(source, directory, oracle.frontend)
    arguments = [tokens.get(value, value) for value in case["arguments"]]
    return arguments, overrides, output, identities, barrier


def source_preservation(source, directory, oracle, snapshot):
    wanted = {item["path"]: oracle.frontend.payload(source, item["path"]) for item in source["files"]}
    if snapshot["applicable"]:
        for item in source["setup"]["replacements"]:
            wanted[item["path"]] = item["text"].encode("utf-8")
    return ["source bytes changed: " + name for name, data in wanted.items()
            if not (directory / name).is_file() or (directory / name).read_bytes() != data]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-output", type=Path, default=ROOT / "compiler/target/ci/selfhost")
    parser.add_argument("--candidate", type=Path, help="preliminary only; not a final-stage receipt")
    parser.add_argument("--case", action="append", default=[], help="preliminary candidate case selection")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-driverjson")
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()
    if args.case and not args.candidate:
        parser.error("--case is permitted only with --candidate")
    if args.timeout < 1 or sys.platform not in COUNTS:
        parser.error("positive timeout and a declared native CI platform are required")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    bound, caches = {}, None
    report = {"schema": "yavo-selfhost-driverjson-acceptance/1", "status": "running", "work": str(work),
              "formal": args.candidate is None, "platform": sys.platform, "machine": platform.machine(),
              "scope": "build/run JSON prefix, source identity, native streams and effects",
              "commands": [], "cases": [], "checks": [], "excluded": []}
    environment = dict(os.environ)
    for name in ("YAVO_HOME", "YAVO_CC", "YAVO_CACHE_TRACE", "YAVO_DRIVER_PROBE_MODE"):
        environment.pop(name, None)

    def checkpoint():
        execution.save(work / "receipt.json", report)
        execution.save(output / "receipt.json", report)

    def check(name, passed, **detail):
        report["checks"].append({"id": name, "passed": bool(passed), **detail})
        checkpoint()
        if not passed:
            raise ValueError("required check failed: " + name)

    def command(label, arguments, directory, overrides, stdin=None):
        record, out, err = execution.execute(arguments, work / "commands" / label, directory,
                                              environment, overrides, args.timeout, stdin=stdin)
        report["commands"].append({"id": label, **record})
        checkpoint()
        return record, out, err

    try:
        manifest, oracle = load_contract(bound)
        report["frozen_contract"] = producers.bind(bound, FIXTURES / "freeze.json")
        report["oracle_controls"] = oracle_controls(manifest, oracle)
        check("independent_oracle_controls", all(row["passed"] for row in report["oracle_controls"]))
        for path in (Path(__file__), ROOT / "tools/ci/csv_support.py", ROOT / "tools/ci/selfhost_driver.py",
                     ROOT / "tools/ci/selfhost_diagnostics.py", FIXTURES / "native_probe.c",
                     ROOT / "compiler/runtime/yavo_rt.h", ROOT / "compiler/toolchain.lock"):
            producers.bind(bound, path)
        version = producers.lock_version()
        if args.candidate:
            drivers = [("candidate", args.candidate.resolve())]
            producers.bind(bound, drivers[0][1])
            zig = producers.installed_zig(version)
        else:
            drivers, bootstrap = producers.bootstrap_drivers(args.bootstrap_output, bound)
            report["bootstrap"] = bootstrap
            zig = Path(bootstrap["zig"]["path"])
        producers.bind(bound, zig)
        if zig.parent.name != "zig-" + producers.host_key() + "-" + version or zig.parent.parent.name != "toolchains":
            raise ValueError("pinned Zig installation layout differs")
        zig_home = zig.parent.parent.parent
        caches = work / "zig-caches"
        for name in ("global", "local"):
            (caches / name).mkdir(parents=True)
        record, out, err = command("locked-zig-version", [zig, "version"], work, {})
        check("locked_zig", producers.completed(record) and out.strip() == version.encode("utf-8") and not err)
        probe = work / ("native-probe" + EXE)
        probe_args = [zig, "cc", "-std=c17", "-O2", FIXTURES / "native_probe.c", "-o", probe]
        if os.name == "nt":
            probe_args.append("-municode")
        record, _, _ = command("probe-build", probe_args, work,
                               {"ZIG_GLOBAL_CACHE_DIR": str(caches / "global"), "ZIG_LOCAL_CACHE_DIR": str(caches / "local")})
        check("native_probe_build", producers.completed(record) and probe.is_file())
        producers.bind(bound, probe)
        record, out, err = command("probe-argv-control", [probe, *manifest["probe_control_arguments"]], work,
                                   {"YAVO_DRIVER_PROBE_MODE": "control"})
        check("native_probe_argv_control", producers.completed(record) and not out and not err
              and producers.read_probe_arguments(work / "child-argv.bin")[1:] == manifest["probe_control_arguments"])
        raw_case = next(case for case in manifest["cases"] if case["id"] == "raw_child_bytes_exit7")
        record, out, err = command("probe-raw-control", [probe], work,
                                   {"YAVO_DRIVER_PROBE_MODE": "run-raw"}, bytes.fromhex(raw_case["stdin_hex"]))
        check("native_probe_raw_control", producers.completed(record, 7)
              and out == bytes.fromhex(raw_case["expected"]["stdout_tail_hex"])
              and err == bytes.fromhex(raw_case["expected"]["stderr"]["hex"])
              and (work / "child-stdin.bin").read_bytes() == bytes.fromhex(raw_case["stdin_hex"]))
        selected = []
        for case in manifest["cases"]:
            if sys.platform not in case["platforms"]:
                report["excluded"].append({"id": case["id"], "reason": "frozen POSIX-only case"})
            elif not args.case or case["id"] in args.case:
                selected.append(case)
        if args.case and set(args.case) != {case["id"] for case in selected}:
            raise ValueError("unknown or inapplicable preliminary case")
        check("selected_case_inventory", bool(selected) and (bool(args.case) or len(selected) == COUNTS[sys.platform]))
        copies = []
        for label, compiler in drivers:
            destination = work / "compiler copies 编译器" / label / ("yavo selfhost" + EXE)
            destination.parent.mkdir(parents=True)
            shutil.copyfile(compiler, destination)
            destination.chmod(0o700)
            identity = producers.bind(bound, destination)
            if identity["sha256"] != execution.digest(compiler):
                raise ValueError("copied compiler identity differs")
            copies.append((label, destination))
        report["drivers"] = [{"id": label, **producers.bind(bound, path)} for label, path in copies]
        for label, compiler in copies:
            for case in selected:
                source = manifest["sources"][case["source"]]
                directory = work / "cases" / label / case["id"]
                arguments, overrides, binary, identities, snapshot = materialize(
                    case, source, directory, oracle, probe, version, zig_home, caches, bound)
                command_id = label + "-" + case["id"]
                prefix = (PrefixBarrier(source, directory, work / "commands" / command_id / "stdout.bin", oracle)
                          if case.get("probe_mode") == "prefix-barrier" else None)
                snapshot.start()
                if prefix is not None:
                    prefix.start()
                try:
                    record, out, err = command(command_id, [compiler, *arguments], directory, overrides,
                                               bytes.fromhex(case["stdin_hex"]))
                finally:
                    snapshot_result = snapshot.finish()
                    snapshot.archive_regular_file()
                    prefix_result = prefix.finish() if prefix is not None else None
                failures = oracle.check_result(source, case, out, err, record["exit_code"], directory)
                if record["timed_out"] or record["launch_error"]:
                    failures.append("driver timeout or launch error")
                failures += snapshot_result["errors"]
                if prefix_result is not None:
                    failures += prefix_result["errors"]
                row = {"id": case["id"], "driver": label, "kind": case["kind"], "source": case["source"],
                       "command": record, "sources": identities, "snapshot": snapshot_result,
                       "prefix_barrier": prefix_result, "expected": case["expected"]}
                if case["kind"] == "real_build" and producers.completed(record):
                    if not binary.is_file():
                        failures.append("real build did not create executable")
                    else:
                        row["binary"] = producers.bind(bound, binary)
                        child, child_out, child_err = command(command_id + "-program", [binary, *case["program_arguments"]],
                                                             directory, overrides, bytes.fromhex(case["program_stdin_hex"]))
                        program_case = {"json": False, "phase": "driver", "expected": case["expected"]["program"]}
                        failures += oracle.check_result(source, program_case, child_out, child_err, child["exit_code"], directory)
                        if child["timed_out"] or child["launch_error"]:
                            failures.append("built program timeout or launch error")
                        row["program"] = child
                backend_record = directory / "backend-argv.bin"
                if case["backend"] == "probe":
                    if not backend_record.is_file():
                        failures.append("controlled backend did not run")
                    else:
                        values = producers.read_probe_arguments(backend_record)
                        row["backend_argv"] = values
                        adapted = {**case, "backend_flags": "release" if "-O2" in case["backend_flags"] else "debug"}
                        failures += producers.verify_backend_arguments(values, adapted, directory, binary)
                        if "--json" in values or "--json-diagnostics" in values:
                            failures.append("diagnostic CLI flag leaked to backend argv")
                elif case["backend"] == "trap" and backend_record.exists():
                    failures.append("forbidden backend invocation")
                child_record = directory / "child-argv.bin"
                if case.get("probe_mode") in ("run-raw", "prefix-barrier", "run-exit-dirty", "run-signal"):
                    if not child_record.is_file():
                        failures.append("controlled child did not run")
                    else:
                        values = producers.read_probe_arguments(child_record)
                        wanted = arguments[arguments.index("--") + 1:]
                        row["child_argv"] = values
                        if values[1:] != wanted:
                            failures.append("opaque child argv changed")
                if "recorded_stdin_hex" in case["expected"]:
                    path = directory / "child-stdin.bin"
                    if not path.is_file() or path.read_bytes() != bytes.fromhex(case["expected"]["recorded_stdin_hex"]):
                        failures.append("raw child stdin bytes")
                    else:
                        row["recorded_stdin"] = execution.identity(path)
                if case["setup"] == "existing_output" and case["kind"] != "real_build":
                    if not binary.is_file() or binary.read_bytes() != producers.OLD_OUTPUT:
                        failures.append("pre-existing output changed")
                clean, residue = producers.inspect_cleanup(directory, case["expected"]["temporary"])
                failures += clean + source_preservation(source, directory, oracle, snapshot_result)
                row.update(passed=not failures, failures=failures, temporary_residue=residue)
                report["cases"].append(row)
                checkpoint()
                print(label + "/" + case["id"] + ": " + ("PASS" if not failures else "FAIL " + repr(failures)), flush=True)
        changed = [name for name, expected in bound.items() if not Path(name).is_file() or execution.digest(name) != expected]
        check("inputs_unchanged_during_run", not changed, changed=changed)
        report["passed"] = sum(case["passed"] for case in report["cases"])
        report["failed"] = sum(not case["passed"] for case in report["cases"])
        report["driver_count"] = len(copies)
        report["applicable_cases_per_driver"] = len(selected)
        report["case_count"] = len(report["cases"])
        report["kind_counts"] = dict(Counter(case["kind"] for case in report["cases"]))
        check("complete_case_inventory", len(report["cases"]) == len(selected) * len(copies))
        report["status"] = ("preliminary_passed" if args.candidate else "passed") if report["failed"] == 0 else "failed"
    except Exception as error:
        report["status"] = "failed"
        report["error"] = repr(error)
        print("FAIL: " + repr(error), flush=True)
    finally:
        removed_links = []
        for path in work.rglob("*"):
            if path.is_symlink():
                removed_links.append({"path": str(path), "target": os.readlink(path), "removed_after_execution": True})
                path.unlink()
        report["materialized_symlinks"] = removed_links
        if caches is not None and caches.exists():
            shutil.rmtree(caches)
        report["bound_inputs"] = [{"path": name, "sha256": sha} for name, sha in sorted(bound.items())]
        report["checks_passed"] = sum(check["passed"] for check in report["checks"])
        report["checks_failed"] = sum(not check["passed"] for check in report["checks"])
        checkpoint()
    return 0 if report["status"] in ("passed", "preliminary_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

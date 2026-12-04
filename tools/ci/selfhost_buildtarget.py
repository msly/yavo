#!/usr/bin/env python3
"""Verify explicit build targets on both self-hosted bootstrap producers."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
import csv_support as execution
import selfhost_diagnostics as diagnostics
import selfhost_driver as driver
import selfhost_driveremit as previous

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "selfhost/tests/buildtarget84"
RUN_PROMOTION = ROOT / "selfhost/tests/runtarget85/legacy-promotion.json"
PROBE = ROOT / "selfhost/tests/driver49/native_probe.c"
HOSTS = {"linux", "darwin", "win32"}
TARGETS = {
    "x86_64-linux-musl": ("ELF", 62), "aarch64-linux-musl": ("ELF", 183),
    "x86_64-windows-gnu": ("PE32+", 0x8664), "aarch64-windows-gnu": ("PE32+", 0xaa64),
    "x86_64-macos": ("Mach-O", 0x1000007), "aarch64-macos": ("Mach-O", 0x100000c),
}
GUARDS = {
    "source_guard": "refusing to overwrite a source file",
    "conflict": "refusing to use the same file for C and executable output",
    "pdb_conflict": "refusing to use the same file for C and debug symbols",
    "program_pdb_conflict": "refusing to use the same file for executable and debug symbols",
}
PDB_MAGIC = b"Microsoft C/C++ MSF 7.00\r\n\x1aDS\0\0\0"


def require(test, message):
    if not test:
        raise ValueError(message)


def executable_header(data, target):
    """Read executable and machine fields, with bounds checks on declared headers."""
    if data.startswith(b"\x7fELF"):
        fmt = "ELF"
        require(len(data) >= 64 and data[4:7] == b"\x02\x01\x01", "ELF64 little-endian")
        kind, machine, version, entry, phoff = struct.unpack_from("<HHIQQ", data, 16)
        size, count = struct.unpack_from("<HH", data, 54)
        require(kind in (2, 3) and version == 1 and entry and phoff >= 64 and size >= 56 and count
                and phoff + size * count <= len(data), "ELF executable/program headers")
        types = []
        for i in range(count):
            pos = phoff + i * size
            segment, = struct.unpack_from("<I", data, pos)
            types.append(segment)
            if segment == 2:  # PT_DYNAMIC
                offset, = struct.unpack_from("<Q", data, pos + 8)
                length, = struct.unpack_from("<Q", data, pos + 32)
                require(length % 16 == 0 and offset + length <= len(data), "ELF dynamic segment bounds")
                for dyn in range(offset, offset + length, 16):
                    tag, = struct.unpack_from("<Q", data, dyn)
                    if tag == 0:
                        break
                    require(tag != 1, "musl target has a DT_NEEDED dependency")
        require(1 in types and 3 not in types, "musl target requires PT_LOAD and no PT_INTERP")
    elif data.startswith(b"MZ"):
        fmt = "PE32+"
        require(len(data) >= 64, "DOS header")
        off, = struct.unpack_from("<I", data, 60)
        require(64 <= off and off + 26 <= len(data) and data[off:off + 4] == b"PE\0\0", "PE header")
        machine, sections = struct.unpack_from("<HH", data, off + 4)
        size, flags, magic = struct.unpack_from("<HHH", data, off + 20)
        require(sections and size >= 112 and off + 24 + size + 40 * sections <= len(data)
                and flags & 2 and not flags & 0x2000 and magic == 0x20b, "PE executable/PE32+")
    elif data.startswith(b"\xcf\xfa\xed\xfe"):
        fmt = "Mach-O"
        require(len(data) >= 32, "Mach-O 64-bit header")
        machine, _, kind, count, size = struct.unpack_from("<IIIII", data, 4)
        require(kind == 2 and count and 32 + size <= len(data), "Mach-O executable/load commands")
        at = 32
        entry = False
        for _ in range(count):
            require(at + 8 <= 32 + size, "Mach-O command header")
            cmd, length = struct.unpack_from("<II", data, at)
            require(length >= 8 and at + length <= 32 + size, "Mach-O command size")
            entry |= cmd in (5, 0x80000028)  # LC_UNIXTHREAD or LC_MAIN
            at += length
        require(entry and at == 32 + size, "Mach-O entry command")
    else:
        raise ValueError("unrecognized executable format")
    require((fmt, machine) == TARGETS[target], "executable format/architecture differs from " + target)
    result = {"format": fmt, "machine": machine, "bits": 64, "arch": target.split("-")[0]}
    if fmt == "ELF":
        result["static_linked"] = True
    return result


def header_controls():
    checked = []
    for target, (fmt, machine) in TARGETS.items():
        if fmt == "ELF":
            data = bytearray(120)
            data[:7] = b"\x7fELF\x02\x01\x01"
            struct.pack_into("<HHIQQ", data, 16, 2, machine, 1, 4096, 64)
            struct.pack_into("<HH", data, 54, 56, 1)
            struct.pack_into("<I", data, 64, 1)
            wrong = bytearray(data)
            struct.pack_into("<H", wrong, 16, 1)
        elif fmt == "PE32+":
            data = bytearray(240)
            data[:2] = b"MZ"
            struct.pack_into("<I", data, 60, 64)
            data[64:68] = b"PE\0\0"
            struct.pack_into("<HH", data, 68, machine, 1)
            struct.pack_into("<HHH", data, 84, 112, 2, 0x20b)
            wrong = bytearray(data)
            struct.pack_into("<H", wrong, 86, 0x2002)
        else:
            data = bytearray(56)
            data[:4] = b"\xcf\xfa\xed\xfe"
            struct.pack_into("<IIIII", data, 4, machine, 0, 2, 1, 24)
            struct.pack_into("<II", data, 32, 0x80000028, 24)
            wrong = bytearray(data)
            struct.pack_into("<I", wrong, 12, 1)
        executable_header(data, target)
        other_cpu = next(t for t in TARGETS if TARGETS[t][0] == fmt and t != target)
        other_os = next(t for t in TARGETS if TARGETS[t][0] != fmt)
        for sample, expected in ((data, other_cpu), (data, other_os), (wrong, target), (data[:24], target)):
            try:
                executable_header(sample, expected)
            except ValueError:
                continue
            raise ValueError("header oracle accepted negative control: " + expected)
        checked.append(target)
    return checked


def selected(cases, producer, platform, host):
    def applies(c):
        if platform not in c.get("platforms", HOSTS):
            return False
        if c["kind"] != "product":
            return True
        return target_matches(c["target"], host) or (producer == "stage2" and host == "x86_64-linux")
    return [c for c in cases if applies(c)]


def target_matches(target, host):
    return "-".join(target.split("-")[:2]) == host


def promote_run_boundary(cases, record, host):
    original = record["frozen_case"]
    matches = [case for case in cases if case["id"] == original["id"]]
    require(matches == [original], "run target promotion requires the original buildtarget84 case")
    expectation = record["matching_expectation"] if host == record["matching_host"] else record["foreign_expectation"]
    promoted = {"id": original["id"], "args": original["args"], **expectation}
    return [promoted if case["id"] == original["id"] else case for case in cases]


def load_contract(bound):
    freeze = json.loads((SUITE / "freeze.json").read_bytes())
    driver.bind(bound, SUITE / "freeze.json")
    require(freeze["schema"] == "yavo-buildtarget84-freeze/1" and freeze["independent_expectations"], "freeze")
    for name, sha in freeze["sha256"].items():
        path = (ROOT / name).resolve()
        require(path.is_relative_to(ROOT) and driver.bind(bound, path)["sha256"] == sha, "frozen input: " + name)
    prior, oracle, sources = previous.load_contract(bound)
    m = json.loads((SUITE / "cases.json").read_bytes())
    cases = m["cases"]
    require(m["baseline"] == freeze["baseline"] and m["schema"] == "yavo-buildtarget84-cases/1"
            and len(cases) == len({c["id"] for c in cases}) == freeze["case_count"] == 44, "case inventory")
    require(m["product"] == prior["products"][m["source"]] and set(m["targets"]) == TARGETS.keys(),
            "frozen source product and target vocabulary")
    require([c["target"] for c in cases if c["kind"] == "product"] == list(TARGETS), "target inventory")
    identity = driver.bind(bound, RUN_PROMOTION)
    require(identity["sha256"] == "1b2d7e0f9711e64995bcdfbc69934d76e6d7b88f814e8b6bc2158607e6b42f2d", "run target promotion record")
    promotion = json.loads(RUN_PROMOTION.read_bytes())
    require(promotion["base_cases_sha256"] == bound[str(SUITE / "cases.json")]
            and promotion["base_freeze_sha256"] == bound[str(SUITE / "freeze.json")], "run target promotion inputs")
    counts = {}
    for platform, host, expected in (("linux", "x86_64-linux", [39, 44]),
                                     ("darwin", "aarch64-macos", [39, 39]),
                                     ("win32", "x86_64-windows", [37, 37])):
        counts[platform] = [len(selected(cases, stage, platform, host)) for stage in ("stage1", "stage2")]
        require(counts[platform] == expected, "per-producer case inventory: " + platform)
    m["cases"] = promote_run_boundary(cases, promotion, driver.host_key())
    return m, oracle, sources, {"counts": counts, "executable_headers": header_controls(),
                                "run_target_promotion": promotion["frozen_case"]["id"]}


def check_backend(argv, expected_zig, case, cwd, run_mode):
    require(Path(argv[0]).resolve() == expected_zig.resolve(), "host-selected pinned Zig path")
    flags = ["cc", "-std=c17", "-fno-strict-aliasing"]
    if "target" in case:
        flags.extend(["-target", case["target"]])
    flags += ["-DYV_ALLOC_CHECK"]
    flags += ["-O2", "-s"] if "--release" in case["args"] and not run_mode else ["-O0", "-g"]
    require(argv[1:1 + len(flags)] == flags, "exact cc flags/order: " + repr(argv[1:]))
    tail = argv[1 + len(flags):]
    require(len(tail) == 5 and tail[0] == "-I" and tail[3] == "-o", "exact backend operands")
    private = Path(tail[1])
    require(private.is_absolute() and private.parent == cwd / "temporary" and Path(tail[2]) == private / "main.c",
            "private C/include paths")
    output = private / ("program" + driver.EXE) if run_mode else cwd / case["program"].replace("@exe", driver.EXE)
    require((cwd / tail[4]).resolve() == output.resolve(), "target-dependent program output: " + tail[4])


def run_case(case, compiler, cwd, logs, zig, probe, cache, timeout, m, oracle, sources, row):
    cwd.mkdir(parents=True)
    kind = case["kind"]
    source = sources[case.get("source", m["source"])]
    for name, data in source["data"].items():
        path = cwd / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if case.get("multi"):
        (cwd / "main.yv").rename(cwd / "multi.part.yv")
    for name in case.get("setup", []):
        (cwd / name).write_bytes(b"existing output\n")
    if "link" in case:
        name, other = case["link"]
        os.link(cwd / other, cwd / name)
    program = cwd / case.get("program", "unused").replace("@exe", driver.EXE)
    env = driver.checked_environment(cwd, (zig if kind == "product" else probe).parent.parent.parent, cache)
    env["YAVO_DRIVER_PROBE_MODE"] = "run-signal" if kind == "passthrough" else "missing-output"
    if kind == "volume":
        (cwd / "CaseProbe").write_bytes(b"case probe")
        row["case_insensitive"] = (cwd / "caseprobe").exists()
        (cwd / "CaseProbe").unlink()
    before = diagnostics.inventory(cwd)
    expected = dict(before)

    def run(name, argv):
        result = execution.execute(argv, logs / name, cwd, os.environ, env, timeout)
        row["commands"][name] = result[0]
        require(not result[0]["timed_out"] and not result[0]["launch_error"], name + " launch/timeout")
        return result

    def observe(path):
        value = {"kind": "file", "bytes": path.stat().st_size, "sha256": execution.digest(path)}
        expected[path.relative_to(cwd).as_posix()] = value
        return {k: v for k, v in value.items() if k != "kind"}

    if kind == "product":
        standalone = logs / "standalone.c"
        cmd, out, err = run("standalone", [compiler, "emit-c", "main.yv", "-o", standalone])
        require(driver.completed(cmd) and not out and not err and previous.sha_size(standalone.read_bytes()) == m["product"],
                "independent standalone C identity")
    cmd, out, err = run("test", [compiler, *case["args"]])
    guard = case.get("expected")
    if kind == "volume" and row["case_insensitive"]:
        guard = "program_pdb_conflict"
    status, expected_err = 0, b""
    if kind == "usage":
        diagnostic = (case["diagnostic"] + "\n").encode() if case["diagnostic"] else b""
        require(driver.completed(cmd, 2) and not out and err.startswith(diagnostic + b"usage:")
                and err.endswith(b"\n"), "usage/status: " + repr(err[:200]))
    elif kind == "passthrough":
        require(driver.completed(cmd, 75 if os.name == "nt" else 143) and not out and not err,
                "child status/streams after opaque arguments")
    else:
        if guard == "export_exists":
            status, expected_err = 3, b"cannot write output\n"
        elif guard:
            status, expected_err = 2, (GUARDS[guard] + "\n").encode()
        elif kind == "read":
            status, expected_err = 3, b"cannot read input\n"
        elif kind == "frontend":
            status = 1
        require(driver.completed(cmd, status) and err == expected_err,
                f"status/stderr: expected {status} {expected_err!r}, got {cmd['exit_code']} {err[:300]!r}")
        if "--json" in case["args"] and kind != "read":
            failures = oracle.check_output({"exit": status, "document": previous.document(source, oracle)}, out, b"", status)
            require(not failures, "frontend JSON: " + repr(failures))
        else:
            require(not out, "unexpected stdout")

    if (kind in ("probe", "volume") and not guard) or kind == "passthrough":
        capture = cwd / "backend-argv.bin"
        argv = driver.read_probe_arguments(capture)
        check_backend(argv, probe, case, cwd, kind == "passthrough")
        row["backend_argv"] = argv
        observe(capture)
    if kind == "passthrough":
        capture = cwd / "child-argv.bin"
        argv = driver.read_probe_arguments(capture)
        require(argv[1:] == case["child"] and Path(argv[0]).name == "program" + driver.EXE, "run child argv")
        row["child_argv"] = argv
        observe(capture)
    if "export" in case:
        path = cwd / case["export"]
        row["export"] = observe(path)
        require(row["export"] == m["product"], "target-independent persistent C")
        if kind == "product":
            require(path.read_bytes() == standalone.read_bytes(), "standalone/persistent C bytes")
    if "alias" in case:
        require(os.path.samefile(cwd / case["alias"], cwd / case["export"]), "late alias to persistent C")
    if "link" in case:
        require(os.path.samefile(cwd / case["link"][0], cwd / case["link"][1]), "hardlink identity preserved")
    if kind == "product":
        target = case["target"]
        data = program.read_bytes()
        row["product"] = {"name": program.name, "target": target, **observe(program), **executable_header(data, target)}
        if "-windows-" in target and "--release" not in case["args"]:
            pdb = program.with_suffix(".pdb")
            require(pdb.read_bytes().startswith(PDB_MAGIC), "Debug PDB header")
            row["pdb"] = {"name": pdb.name, **observe(pdb)}
        native = target_matches(target, driver.host_key())
        row["executed"] = native
        if native:
            child, stdout, stderr = run("program", [program])
            require(driver.completed(child) and stdout == b"42\n" and not stderr, "target program streams/status")
    failures, _ = driver.inspect_cleanup(cwd, "clean")
    require(not failures, "temporary cleanup: " + repr(failures))
    actual = diagnostics.inventory(cwd)
    differences = [k for k in sorted(expected.keys() | actual.keys()) if expected.get(k) != actual.get(k)]
    require(not differences, "filesystem differences: " + repr(differences))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--candidate", type=Path)
    modes.add_argument("--bootstrap-output", type=Path)
    modes.add_argument("--check-contract", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/selfhost-buildtarget")
    parser.add_argument("--timeout", type=int, default=600, help="seconds per command")
    parser.add_argument("--zig-cache", type=Path, help="reuse global/ and local/ Zig caches below this directory")
    args = parser.parse_args()
    bound = {}
    manifest, oracle, sources, controls = load_contract(bound)
    if args.check_contract:
        print(json.dumps({"status": "passed", **controls}))
        return 0
    require(sys.platform in HOSTS and args.timeout > 0, "unsupported platform or timeout")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=output))
    report = {"schema": "yavo-selfhost-buildtarget-acceptance/1", "formal": args.candidate is None,
              "status": "running", "platform": sys.platform, "host": driver.host_key(), "work": str(work),
              "controls": controls, "cases": []}

    def save():
        for directory in (work, output):
            driver.save(directory / "receipt.json", report)

    try:
        version = driver.lock_version()
        if args.candidate:
            drivers = [("candidate", args.candidate.resolve())]
            zig = driver.installed_zig(version)
        else:
            drivers, bootstrap = driver.bootstrap_drivers(args.bootstrap_output or ROOT / "compiler/target/ci/selfhost", bound)
            report["bootstrap"] = bootstrap
            zig = Path(bootstrap["zig"]["path"])
        require(zig.parent.name == "zig-" + driver.host_key() + "-" + version, "pinned host Zig layout")
        for path in (__file__, execution.__file__, diagnostics.__file__, previous.__file__, driver.__file__, zig):
            driver.bind(bound, path)
        report["drivers"] = [{"id": label, **driver.bind(bound, path)} for label, path in drivers]
        inventory = {label: selected(manifest["cases"], label, sys.platform, driver.host_key()) for label, _ in drivers}
        report["applicable_cases"] = {label: [c["id"] for c in cases] for label, cases in inventory.items()}
        with tempfile.TemporaryDirectory(prefix="yavo-buildtarget-cache-") as temp:
            cache = args.zig_cache.resolve() if args.zig_cache else Path(temp)
            probe = work / "probe-home/toolchains" / zig.parent.name / zig.name
            probe.parent.mkdir(parents=True)
            probe_args = [zig, "cc", "-std=c17", "-O2", "-s", PROBE, "-o", probe]
            if os.name == "nt":
                probe_args.append("-municode")
            cmd, _, err = execution.execute(probe_args, work / "commands/probe-build", work, os.environ,
                                           {"ZIG_GLOBAL_CACHE_DIR": str(cache / "global"),
                                            "ZIG_LOCAL_CACHE_DIR": str(cache / "local")}, args.timeout)
            report["probe_build"] = cmd
            require(driver.completed(cmd) and probe.is_file(), "compile native probe: " + repr(err[:300]))
            driver.bind(bound, probe)
            for label, compiler in drivers:
                for case in inventory[label]:
                    row = {"id": case["id"], "kind": case["kind"], "driver": label, "passed": False, "commands": {}}
                    try:
                        run_case(case, compiler, work / "cases" / label / case["id"],
                                 work / "commands" / label / case["id"], zig, probe, cache,
                                 args.timeout, manifest, oracle, sources, row)
                        row["passed"] = True
                    except Exception as error:
                        row["error"] = repr(error)
                    report["cases"].append(row)
                    print(label + "/" + case["id"] + ": " + ("PASS" if row["passed"] else row["error"]), flush=True)
                    if case["kind"] == "product":
                        save()
                save()
        require(all(execution.digest(path) == sha for path, sha in bound.items()), "bound input changed")
        report["case_count"] = len(report["cases"])
        report["passed"] = sum(row["passed"] for row in report["cases"])
        report["failed"] = report["case_count"] - report["passed"]
        require(report["case_count"] == sum(map(len, inventory.values())) and not report["failed"], "failed or missing cases")
        report["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as error:
        report.update(status="failed", error=repr(error))
        print("FAIL: " + repr(error), flush=True)
    finally:
        report["input_identities"] = bound
        save()
    return 0 if report["status"] in ("passed", "preliminary_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

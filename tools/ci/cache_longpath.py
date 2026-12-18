#!/usr/bin/env python3
"""Early native long-cache-path regression; not a substitute for qualified Full.

Exercise the actual compiler driver, unchanged memo format, and byte/identity
checks. Pure path spelling assertions run on all hosts (including Linux).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys

sys.dont_write_bytecode = True
import csv_support as support
import csv_check
import selfhost_driver as driver

ROOT = support.ROOT
TRACE = re.compile(rb"^yavo: build cache (hit|miss) ([0-9a-f]{64})$", re.MULTILINE)
MEMO = re.compile(r"selfhost-output-v1-([0-9a-f]{64})-([0-9a-f]{64})\.memo")
EXTENDED = "\\\\?\\"
UNC = "\\\\"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def windows_units(text):
    return len(text.encode("utf-16-le")) // 2


def stage_driver_sources(pure, inputs):
    """Stage the bootstrap's checked-in compiler modules, not its entry."""
    source_dir = ROOT / "selfhost"
    spec = importlib.util.spec_from_file_location("cache_longpath_bootstrap", source_dir / "bootstrap.py")
    bootstrap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bootstrap)
    for name in bootstrap.COMPILER_PARTS:
        if name == bootstrap.COMPILER_ENTRY:
            continue
        source = source_dir / name
        shutil.copyfile(source, pure / name)
        inputs[str(source)] = support.identity(source)


def path_vectors():
    # Preserve the two independent 256-bit fields and the v1 filename.
    marker = "selfhost-output-v1-" + "a" * 64 + "-" + "b" * 64 + ".memo"
    original = r"D:\a\yavo\yavo\compiler\target\ci\execution-retirement\attempt-30hd2cwq\stage1\cache-contracts\module\cache"
    failing = original + "\\" + marker
    require(windows_units(failing) == 261, "actual failed CI path boundary")
    boundary = lambda n: "C:\\" + "x" * (n - 4 - len(marker)) + "\\" + marker
    unicode_path = "C:/cache/目录/" + "x" * 110 + "/" + marker
    unc_path = r"\\server\share" + "\\" + "x" * 115 + "\\" + marker
    relative = "relative/" + "x" * 110 + "/" + marker
    dot = "C:\\cache\\.\\folder\\" + "x" * 110 + "\\" + marker
    parent = "C:\\cache\\..\\folder\\" + "x" * 110 + "\\" + marker
    repeated = "C:\\cache\\\\folder\\" + "x" * 110 + "\\" + marker
    trailing = "C:\\cache.\\folder\\" + "x" * 110 + "\\" + marker
    space = "C:\\cache \\folder\\" + "x" * 110 + "\\" + marker
    device = "\\\\.\\C:\\" + "x" * 110 + "\\" + marker
    drive_relative = "C:" + "x" * 110 + "\\" + marker
    ambiguous = "1:\\" + "x" * 110 + "\\" + marker
    wildcard = "C:\\ca?che\\" + "x" * 110 + "\\" + marker
    bad_unc = "\\\\" + "x" * 110 + "\\" + marker
    explicit = EXTENDED + "C:\\cache/" + marker
    return [
        ("posix-unchanged", failing, False, failing),
        ("short-unchanged", "C:/cache/" + marker, True, "C:/cache/" + marker),
        ("length259", boundary(259), True, boundary(259)),
        ("length260", boundary(260), True, EXTENDED + boundary(260)),
        ("actual-length261", failing, True, EXTENDED + failing),
        ("unicode-mixed-separators", unicode_path, True, EXTENDED + unicode_path.replace("/", "\\")),
        ("unc", unc_path, True, EXTENDED + "UNC\\" + unc_path[2:]),
        ("already-extended", explicit, True, explicit.replace("/", "\\")),
        *[(name, path, True, path) for name, path in [
            ("relative", relative), ("dot", dot), ("parent", parent), ("double-separator", repeated),
            ("trailing-dot", trailing), ("trailing-space", space), ("device", device),
            ("drive-relative", drive_relative), ("invalid-drive", ambiguous),
            ("wildcard", wildcard), ("incomplete-unc", bad_unc)]],
    ]


def path_access(path):
    """Use explicit Win32 spelling only in the independent Python inspector."""
    raw = str(path)
    if os.name != "nt":
        return Path(raw)
    if raw.startswith(EXTENDED):
        return Path(raw)
    return Path(EXTENDED + ("UNC\\" + raw[2:] if raw.startswith(UNC) else raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    evidence = output / "evidence"
    evidence.mkdir()
    report = {"schema": "yavo-cache-longpath/1", "status": "running", "formal": False,
              "platform": sys.platform, "compiler": support.identity(compiler),
              "inputs": {}, "path_vectors": [], "commands": [], "modes": []}
    env = {k: v for k, v in os.environ.items() if k not in
           ("YAVO_CACHE_TRACE", "YAVO_CACHE_DIR", "YAVO_NO_CACHE", "YAVO_CC", "YAVO_ALLOC_CHECK")}
    if "YAVO_HOME" not in env:
        zig, _, _ = support.locked_zig()
        env["YAVO_HOME"] = str(zig.parents[2])
    timeout = support.backend_build_timeout(sys.platform, 120)

    def command(label, argv, cwd, overrides, wanted_stdout=None, wanted_stderr=None, deadline=timeout):
        record, out, err = support.execute(argv, evidence / "commands" / label, cwd, env,
                                           {"LC_ALL": "C", **overrides}, deadline)
        report["commands"].append({"id": label, "command": record})
        require(driver.completed(record), label + " failed: " + repr(err[:500]))
        if wanted_stdout is not None:
            require(out == wanted_stdout, label + " stdout")
        if wanted_stderr is not None:
            require(err == wanted_stderr, label + " stderr")
        return record, out, err

    try:
        # Compile the actual driver module, not a separately implemented path
        # algorithm. Synthetic Windows paths run even on a POSIX host.
        pure = output / "pure"
        pure.mkdir()
        stage_driver_sources(pure, report["inputs"])
        literal = lambda value: json.dumps(value, ensure_ascii=False)
        vectors = path_vectors()
        program = ["use driver", "fn main() {"]
        for name, path, host, expected in vectors:
            program += [f"    assert(driver.memoAccessPath({literal(path)}, {str(host).lower()}) == {literal(expected)})"]
            report["path_vectors"].append({"id": name, "path": path, "windows_host": host, "expected": expected})
        program += [f'    println("path-vectors={len(vectors)}")', "}"]
        source = pure / "main.yv"
        source.write_bytes(("\n".join(program) + "\n").encode("utf-8"))
        shutil.copyfile(source, evidence / "path-vectors.yv")
        exe = pure / ("probe" + driver.EXE)
        command("path-vectors-build", [compiler, "build", source, "-o", exe, "--release"], pure,
                {"YAVO_NO_CACHE": "1"}, b"", b"")
        command("path-vectors-run", [exe], pure, {"YAVO_NO_CACHE": "1"},
                f"path-vectors={len(vectors)}\n".encode(), b"", 30)
        report["path_vectors_passed"] = len(vectors)

        frozen = ROOT / "tools/ci/execution104_cache.json"
        report["inputs"][str(frozen)] = support.identity(frozen)
        modules = json.loads(frozen.read_bytes())["sources"]
        for mode in ("debug", "release"):
            place = output / mode
            place.mkdir()
            source, imported = place / "main.yv", place / "maths.yv"
            source.write_bytes(modules["module_main"]["text"].encode())
            imported.write_bytes(modules["module_one"]["text"].encode())
            # Both the ordinary directory and each component stay within the
            # legacy limit. Only the original memo basename crosses MAX_PATH.
            width = max(12, 150 - windows_units(str(place)) - len("/cache-目录-"))
            cache = place / ("cache-目录-" + "x" * width)
            require(windows_units(str(cache)) < 200, "test cache directory itself too long")
            cache.mkdir()
            expected_path_units = windows_units(str(cache)) + 1 + 153
            require(expected_path_units > 260, "test did not cross legacy MAX_PATH")
            cache_view = path_access(cache)
            require(not list(cache_view.iterdir()), "memo directory initially nonempty")
            binary = place / ("module" + driver.EXE)
            overrides = {"YAVO_CACHE_DIR": str(cache), "YAVO_CACHE_TRACE": "1", "YAVO_NO_CACHE": "0"}
            row = {"mode": mode, "cache_root": str(cache), "marker_path_utf16_units": expected_path_units,
                   "phases": []}
            report["modes"].append(row)
            old_exports, keys = {}, []
            current_marker = None
            for phase, wanted, stdout in (("cold", "miss", b"1\n"), ("unchanged", "hit", b"1\n"),
                                          ("corrupt-record", "miss", b"1\n"), ("recovered", "hit", b"1\n"),
                                          ("edited", "miss", b"2\n"), ("edited-hit", "hit", b"2\n")):
                if phase == "corrupt-record":
                    require(current_marker is not None, "missing marker to corrupt")
                    current_marker.write_bytes(b"0" * (129 if os.name == "nt" and mode == "debug" else 64))
                if phase == "edited":
                    imported.write_bytes(modules["module_two"]["text"].encode())
                c = place / (phase + ".c")
                before = csv_check.output_identity(binary) if binary.is_file() else None
                pdb = binary.with_suffix(".pdb")
                pdb_before = csv_check.output_identity(pdb) if pdb.is_file() else None
                argv = [compiler, "build", source, "-o", binary, "--emit-c", c]
                if mode == "release":
                    argv.append("--release")
                record, _, err = command(mode + "-" + phase + "-build", argv, place, overrides, b"")
                traces = TRACE.findall(err)
                require(len(traces) == 1 and traces[0][0].decode() == wanted,
                        mode + "/" + phase + " expected " + wanted + ", actual " + repr(err))
                key = traces[0][1].decode()
                keys.append(key)
                after = csv_check.output_identity(binary)
                require(all(support.digest(p) == h for p, h in old_exports.items()), "existing C export changed")
                old_exports[c] = support.digest(c)
                expected = support.digest(binary)
                if os.name == "nt" and mode == "debug":
                    require(pdb.is_file(), "missing Debug PDB")
                    expected += "\n" + support.digest(pdb)
                records = []
                for marker in cache_view.iterdir():
                    parsed = MEMO.fullmatch(marker.name)
                    require(parsed is not None and marker.is_file() and not marker.is_symlink(), "unexpected memo entry")
                    if parsed.group(1) == key and marker.read_bytes() == expected.encode("ascii"):
                        records.append(marker)
                require(len(records) >= 1, "long-path memo missing or not bound to binary/PDB")
                current_marker = records[-1]
                if wanted == "hit":
                    require(before == after, "hit replaced output")
                    if os.name == "nt" and mode == "debug":
                        require(pdb_before == csv_check.output_identity(pdb), "hit replaced PDB")
                    if os.name == "nt":
                        require(record["process_tree"]["kind"] == "win32-job"
                                and record["process_tree"]["after_cleanup"]["total_processes"] == 1
                                and record["process_tree"]["after_cleanup"]["active_processes"] == 0,
                                "hit spawned a backend process")
                snap = evidence / mode / phase
                snap.mkdir(parents=True)
                shutil.copyfile(binary, snap / binary.name)
                shutil.copyfile(c, snap / c.name)
                if os.name == "nt" and mode == "debug":
                    shutil.copyfile(pdb, snap / pdb.name)
                (snap / "memo.bin").write_bytes(current_marker.read_bytes())
                command(mode + "-" + phase + "-run", [binary], place, {"YAVO_NO_CACHE": "1"}, stdout, b"", 30)
                row["phases"].append({"phase": phase, "classification": wanted, "key": key,
                    "marker_name": current_marker.name, "marker_bytes": support.identity(snap / "memo.bin"),
                    "output_identity_before": before, "output_identity_after": after,
                    "artifacts": [support.identity(p) for p in sorted(snap.iterdir())]})
                support.save(output / "receipt.json", report)
            require(keys[0] == keys[1] == keys[2] == keys[3] != keys[4] == keys[5],
                    "long-path cache key stability/invalidation")
        report["status"] = "passed"
        report["native_builds"] = sum(len(m["phases"]) for m in report["modes"])
    except Exception as error:
        report.update(status="failed", error=type(error).__name__ + ": " + str(error))
    finally:
        support.save(output / "receipt.json", report)
    print(json.dumps({"status": report["status"], "platform": sys.platform,
                      "path_vectors": report.get("path_vectors_passed"), "native_builds": report.get("native_builds"),
                      "error": report.get("error")}))
    return int(report["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())

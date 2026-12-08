"""Run and replay the CSV and dependency-index bootstrap gates with the stage2 compiler."""
import hashlib
import json
import os
from pathlib import Path
import shutil


STDERR_FREEZE = Path(__file__).parent / "tests/applications/data-stderr.json"
STDERR_SHA256 = "ff72c6b09e3801de4463542af936dff7a73b285dd5fcd137fa23a363bab34987"


def stderr_digests(slug, cases):
    raw = STDERR_FREEZE.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == STDERR_SHA256, "historical stderr inventory")
    groups = json.loads(raw)["scenarios_by_stderr_sha256"][slug]
    result = {name: sha for sha, names in groups.items() for name in names}
    require(set(result) == {case["id"] for case in cases} and len(result) == sum(map(len, groups.values())),
            "historical stderr scenario IDs")
    return result


def require(condition, detail):
    if not condition:
        raise ValueError("frozen application: " + detail)


def pack(data, path):
    return {"path": str(path), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def build(support, slug, record, compiler, zig, directory, environment, frontend_environment,
          cc_flags, exe, bound):
    binaries = {}
    sources = sorted(support.APP.glob("*.yv"))
    name = "selfhost-" + slug + exe
    for label in ("debug", "release-a", "release-b"):
        work = directory / "builds" / label
        src = work / "src"
        src.mkdir(parents=True)
        copies = {}
        for original in sources:
            dest = src / original.name
            dest.write_bytes(original.read_bytes())
            copies[original.name] = support.identity(dest)
            require(copies[original.name]["sha256"] == bound[str(original)], "build source: " + original.name)
            bound[str(dest)] = copies[original.name]["sha256"]
        env = support.cache_environment(work, False)
        try:
            emitted, _, err = support.execute([compiler, "emit-c", "src/main.yv", "-o", "program.c"],
                                              work / "emit", work, frontend_environment, dict(env, PATH=""), 60)
            require(emitted["exit_code"] == 0 and not emitted["timed_out"], "emit " + label + ": " + repr(err))
            mode = "debug" if label == "debug" else "release"
            argv = [zig, "cc", *cc_flags[mode], "-I", support.ROOT / "compiler/runtime", "program.c", "-o", name]
            linked, _, err = support.execute(argv, work / "link", work, environment, env, 600)
            require(linked["exit_code"] == 0 and not linked["timed_out"], "link " + label + ": " + repr(err))
            binary, c_file = work / name, work / "program.c"
            row = {"mode": mode, "sources": copies, "emit": emitted, "build": linked,
                   "generated_c": support.identity(c_file), "binary": support.identity(binary)}
            record["builds"][label] = row
            bound[str(c_file)], bound[str(binary)] = row["generated_c"]["sha256"], row["binary"]["sha256"]
            if label != "release-b":
                binaries["selfhost-" + mode] = binary
        finally:
            shutil.rmtree(work / "caches")
    # Release B comes from a different source snapshot, working directory and empty caches.
    a, b = (record["builds"][label] for label in ("release-a", "release-b"))
    for key in ("generated_c", "binary"):
        require(a[key]["sha256"] == b[key]["sha256"], "independent Release rebuild: " + key)
    record["generated_c"] = a["generated_c"]
    return binaries, Path(a["generated_c"]["path"])


def fixture_snapshot(support, case, cwd, absolute):
    _, contents, _, _ = support.load_case(case, absolute)
    tree, files = {}, []
    for item in case["files"]:
        name = support._spelling(item["path"], absolute)
        root = absolute if item["path"].startswith("@abs:") else cwd
        path = (root / name).resolve()
        require(path.is_relative_to(root) and path != root, "fixture outside case root")
        data = contents[name]
        identity = {"path": str(path), "kind": "directory"} if data is None else pack(data, path)
        files.append(identity)
        tree[str(path)] = identity
        parent = path.parent
        while parent != root:
            tree[str(parent)] = {"path": str(parent), "kind": "directory"}
            parent = parent.parent
    return files, [tree[p] for p in sorted(tree)]


def capture_fixture(support, case, cwd, absolute, blobs):
    _, tree = fixture_snapshot(support, case, cwd, absolute)
    actual = {str(p) for root in (cwd, absolute) for p in root.rglob("*")}
    require(actual == {item["path"] for item in tree}, case["id"] + " changed the fixture file set")
    blobs.mkdir(exist_ok=True)
    for item in tree:
        p = Path(item["path"])
        require(not p.is_symlink(), "unexpected fixture symlink")
        if item.get("kind") == "directory":
            require(p.is_dir(), "fixture directory changed")
        else:
            data = p.read_bytes()
            require(pack(data, p) == item, "application changed input bytes: " + str(p))
            blob = blobs / item["sha256"]
            if not blob.exists():
                blob.write_bytes(data)
    return tree


def command(row, logs, args, cwd, env, exit_code, *, cleanup=False):
    require(row == json.loads((logs / "command.json").read_bytes()), "command record " + str(logs))
    require(row["argv"] == list(map(str, args)) and row["cwd"] == str(cwd), "command invocation " + str(logs))
    require(row["environment_overrides" if cleanup else "environment"] == env, "command environment " + str(logs))
    require(row["timed_out"] is False and row["launch_error"] is None and row["exit_code"] == exit_code,
            "command outcome " + str(logs))
    streams = []
    for name in ("stdout", "stderr"):
        path = logs / (name + ".bin")
        data = path.read_bytes()
        require(row[name] == pack(data, path), "stream " + str(path))
        streams.append(data)
    return streams


def check_product(support, record, path):
    require(path.is_file() and not path.is_symlink() and record == support.identity(path),
            "product identity " + str(path))


def verify_builds(support, slug, builds, compiler, zig, directory, cc_flags, exe):
    require(set(builds) == {"debug", "release-a", "release-b"}, "build inventory")
    sources = {p.name: p.read_bytes() for p in support.APP.glob("*.yv")}
    name = "selfhost-" + slug + exe
    for label, item in builds.items():
        work = directory / "builds" / label
        mode = "debug" if label == "debug" else "release"
        require(item["mode"] == mode and set(item["sources"]) == set(sources), label + " source inventory")
        for filename, data in sources.items():
            path = work / "src" / filename
            check_product(support, item["sources"][filename], path)
            require(path.read_bytes() == data, "source snapshot " + filename)
        env = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1", "YAVO_NO_PCH": "1"}
        for key, cache in (("YAVO_CACHE_DIR", "yavo"), ("ZIG_GLOBAL_CACHE_DIR", "zig-global"),
                           ("ZIG_LOCAL_CACHE_DIR", "zig-local"), ("TMP", "temporary"),
                           ("TEMP", "temporary"), ("TMPDIR", "temporary")):
            env[key] = str(work / "caches" / cache)
        command(item["emit"], work / "emit", [compiler, "emit-c", "src/main.yv", "-o", "program.c"],
                work, dict(env, PATH=""), 0)
        command(item["build"], work / "link",
                [zig, "cc", *cc_flags[mode], "-I", support.ROOT / "compiler/runtime", "program.c", "-o", name],
                work, env, 0)
        for key, path in (("binary", work / name), ("generated_c", work / "program.c")):
            check_product(support, item[key], path)
    for key in ("generated_c", "binary"):
        require(builds["release-a"][key]["sha256"] == builds["release-b"][key]["sha256"], "independent Release " + key)


def verify_cleanup(support, item, zig, directory, generated, exe):
    place = directory / "cleanup/selfhost/cleanup-checked"
    src = place / "build"
    originals = {"yavo_rt.h": support.ROOT / "compiler/runtime/yavo_rt.h", "program.c": generated,
                 **{k: support.CONTROLS / k for k in ("exit_check.h", "cleanup_clean.c", "cleanup_leak.c")}}
    require(set(item["copied_inputs"]) == set(originals), "cleanup inputs")
    for name, original in originals.items():
        pair = item["copied_inputs"][name]
        check_product(support, pair["original"], original)
        check_product(support, pair["compiled_copy"], src / name)
        require((src / name).read_bytes() == original.read_bytes(), "cleanup source copy")
    for key, path in (("shim", src / "exit_check.h"), ("runtime", src / "yavo_rt.h"),
                      ("original_generated_c", generated)):
        check_product(support, item[key], path)
    flags = [zig, "cc", "-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s",
             "-I", src, "-include", src / "exit_check.h"]
    env = {"YAVO_ALLOC_CHECK": "1"}
    require([p["id"] for p in item["probes"]] == ["clean", "leak"], "cleanup probe inventory")
    for probe, code in zip(item["probes"], (2, 102)):
        name = probe["id"]
        source = src / ("cleanup_" + name + ".c")
        binary = place / (name + exe)
        check_product(support, probe["source"], source)
        check_product(support, probe["binary"], binary)
        command(probe["build"], place / (name + "-build"), [*flags, source, "-o", binary], place, env, 0, cleanup=True)
        out, err = command(probe["run"], place / (name + "-run"), [binary], place, env, code, cleanup=True)
        require(probe["expected_exit"] == code and probe["passed"] is True and not out and
                (err == b"" if name == "clean" else b"yavo alloc-check: 1 heap block(s) still alive at exit" in err),
                "cleanup control " + name)
    binary = place / ("yavo-test-summary" + exe)
    command(item["application_build"], place / "application-build",
            [*flags, src / "program.c", "-o", binary], place, env, 0, cleanup=True)
    check_product(support, item["binary"], binary)
    return binary


def verify_run(support, case, row, inputs, logs, absolute, binary, blobs, stderr_sha):
    args, _, stdin, wanted = support.load_case(case, absolute)
    env = {"PATH": "", "YAVO_ALLOC_CHECK": "1"}
    record = row["command"]
    out, err = command(record, logs, [binary, *args], inputs, env, wanted["exit"])
    require(out == support.expected_stdout(wanted) and support.stderr_matches(err, wanted)
            and hashlib.sha256(err).hexdigest() == stderr_sha,
            case["id"] + " frozen stdout/stderr")
    require(row["expected"] == wanted and row["id"] == case["id"] and row["passed"] is True
            and row["checks"] == dict.fromkeys(("completed", "exit", "stdout", "stderr"), True), "scenario result")
    if case.get("stdin_error") == "win32-pipe-write-end":
        require(record["stdin"] == {"kind": "win32-pipe-write-end", "api": "ReadFile", "reader_kept_open": True,
                                    "expected_error": 5, "native_precondition": {"success": False, "bytes_read": 0, "error": 5}},
                "unreadable Windows pipe")
    elif case.get("stdin_error"):
        require(record["stdin"] == {"path": str(logs / "stdin-directory"), "kind": "directory-read-error"}, "unreadable stdin")
    else:
        check_product(support, record["stdin"], logs / "stdin.bin")
        require((logs / "stdin.bin").read_bytes() == stdin, "stdin bytes")
    files, tree = fixture_snapshot(support, case, inputs, absolute)
    require(row["input_files"] == files and row["fixture_tree"] == tree, "fixture input inventory")
    for item in tree:
        if "sha256" in item:
            require(pack((blobs / item["sha256"]).read_bytes(), item["path"]) == item, "preserved fixture bytes")
    return wanted["exit"], out, err


def verify(support, slug, record, compiler, zig, directory, cc_flags, exe):
    directory = Path(directory).resolve()
    cases, _, oracle = support.frozen_oracle()
    require(record["passed"] is True and record["oracle"] == oracle and record["application"] == str(support.APP),
            "application and oracle")
    require(record["compilers"] == {"selfhost": support.identity(compiler)} and record["toolchain"] == support.identity(zig)
            and "stage0_generated_c" not in record, "compiler identities")
    require(record["inputs_unchanged"] is True and record["changed_inputs"] == [], "bound inputs")
    builds = record["builds"]
    verify_builds(support, slug, builds, compiler, zig, directory, cc_flags, exe)
    generated = directory / "builds/release-a/program.c"
    check_product(support, record["generated_c"], generated)
    require(set(record["cleanup"]) == {"selfhost"}, "cleanup producer")
    cleanup = verify_cleanup(support, record["cleanup"]["selfhost"], zig, directory, generated, exe)
    artifacts = {"selfhost-debug": Path(builds["debug"]["binary"]["path"]),
                 "selfhost-release": Path(builds["release-a"]["binary"]["path"]), "selfhost-cleanup-release": cleanup}
    require(set(record["artifacts"]) == set(artifacts), "artifact inventory")
    for label, path in artifacts.items():
        check_product(support, record["artifacts"][label], path)
    expected_stderr = stderr_digests(slug, cases)
    rows = record["scenarios"]
    require([r["id"] for r in rows] == [c["id"] for c in cases], "full frozen scenario list")
    for case, row in zip(cases, rows):
        active = os.name in case.get("platforms", [os.name])
        require(row["applicable"] is active, "platform applicability")
        if not active:
            require("artifacts" not in row, "inapplicable scenario executions")
            continue
        require(row["passed"] is True and row["same_stdout_stderr_exit"] is True and
                set(row["artifacts"]) == set(artifacts), "scenario artifact inventory")
        root = directory / "cases" / case["id"]
        signatures = set()
        for label, binary in artifacts.items():
            place = root / label
            signatures.add(verify_run(support, case, row["artifacts"][label], place / "inputs", place / "command",
                                      root / "absolute inputs 資料", binary, directory / "blobs",
                                      expected_stderr[case["id"]]))
        require(len(signatures) == 1, "cross-product observable outputs")
    count = oracle["applicable"]
    counts = {"applicable": count, "ordinary_executions": count * 2,
              "cleanup_executions": count, "executions": count * 3}
    require(all(record[k] == v for k, v in counts.items()), "execution totals")
    return {**counts, "scenarios": len(cases), "release_rebuilds": 2, "cleanup_controls": 2}

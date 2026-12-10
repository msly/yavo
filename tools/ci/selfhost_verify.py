#!/usr/bin/env python3
"""Exercise verify with real bootstrap producers and independently hash its evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import selfhost_driver as driver
import csv_support as support


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def artifact(check):
    raw = Path(check["artifact_path"]).read_bytes()
    require(digest(raw) == check["artifact"], "artifact hash differs for " + check["artifact_path"])
    return raw


def native_evidence(checks, report, data, stderr):
    for key in ("source", "dependencies", "toolchain"):
        value = report["inputs"][key]
        require(isinstance(value, str) and len(value) == 71 and value.startswith("sha256:")
                and all(c in "0123456789abcdef" for c in value[7:]), "native input identity " + key)
    require(all(checks[key]["status"] == "passed" for key in ("front_end", "toolchain", "build")), "native compile")
    artifact(checks["build"])
    test = checks["tests"]
    require(test["status"] == "passed" and test["exit_code"] == 0 and test["timed_out"] is False
            and test["stdout_matches"] is True and test["stderr_matches"] is True,
            "native successful execution and assertions")
    require(test["artifact"] == checks["build"]["artifact"] and test["artifact_unchanged"] is True
            and test["target"] == checks["build"]["target"] and isinstance(test["ran_on"], str)
            and test["ran_on"] == checks["build"]["ran_on"], "native runner/target/artifact binding")
    require(test["stdout"] == data.decode("utf-8") and test["stderr"] == stderr.decode("utf-8")
            and test["stdout_sha256"] == digest(data) and test["stderr_sha256"] == digest(stderr), "native streams and hashes")
    require(report["inputs"]["stdin"] == report["inputs"]["expected_stdout"] == digest(data)
            and report["inputs"]["expected_stderr"] == digest(stderr), "assertion input hashes")
    require(checks["audit"]["scope"] == {"c_runtime": "trusted_pinned", "app": "not_audited",
                                         "dependencies": "not_audited", "stdlib": "not_audited"}, "original audit scope")
    optional = [item for item in checks.values() if item["name"] in ("sanitizers", "reproducible_build")]
    require(len(optional) == 3 and all(item["status"] == "not_run" and item["required"] is False
            and item["artifact"] is None for item in optional), "unrequested optional evidence")


def sanitizer_evidence(item, requested):
    require(item["required"] is True and item["tools"] == requested
            and item["status"] in ("unsupported", "passed"), "sanitizer profile contract")
    if item["status"] == "passed":
        require(item["demonstrated_tools"] == requested and item["exit_code"] == 0
                and item["ran_on"] == item["target"], "native sanitizer execution")
        probes = item["capability_probes"]
        require(len(probes) == len(requested), "probe inventory")
        for tool in requested:
            selected = [probe for probe in probes if probe["tool"] == tool]
            require(len(selected) == 1 and selected[0]["status"] == "passed"
                    and selected[0]["run"]["expected_defect_detected"] is True,
                    "exactly one actual negative capability probe for " + tool)
        artifact(item)
    else:
        require(item["reason"] and item.get("artifact") is None and item.get("build") is None
                and item.get("demonstrated_all") is not True, "unsupported evidence cannot claim complete capability")


def fake_backend(directory, zig, version):
    src = directory / "backend.c"
    home = directory / "test-home"
    exe = home / "toolchains" / zig.parent.name / zig.name
    exe.parent.mkdir(parents=True)
    # The same executable reports a version, then refuses all compilations.
    src.write_text('#include <stdio.h>\n#include <string.h>\n'
                   'int main(int argc, char **argv) {\n'
                   '  if (argc == 2 && !strcmp(argv[1], "version")) { puts("' + version + '"); return 0; }\n'
                   '  fputs("backend failure control\\n", stderr); return 23;\n}\n', encoding="ascii")
    subprocess.run([zig, "cc", "-O2", src, "-o", exe], check=True, timeout=180)
    return home


def override_witness(zig, evidence_dir):
    evidence_dir.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="override-witness-", dir=evidence_dir))
    source, executable = directory / "probe.c", directory / ("probe" + driver.EXE)
    source.write_bytes(b'#include <stdio.h>\n#include <stdlib.h>\n#ifdef _WIN32\n#include <wchar.h>\n#endif\n'
                       b'int main(void) {\n#ifdef _WIN32\n'
                       b'const wchar_t *name = _wgetenv(L"YAVO_VERIFY_TEST_MARKER");\n'
                       b'FILE *out = name ? _wfopen(name, L"wb") : NULL;\n#else\n'
                       b'const char *name = getenv("YAVO_VERIFY_TEST_MARKER");\n'
                       b'FILE *out = name ? fopen(name, "wb") : NULL;\n#endif\n'
                       b'if (!out) return 90;\nif (fputs("invoked\\n", out) < 0) return 91;\n'
                       b'return fclose(out) == 0 ? 0 : 92;\n}\n')
    env = {"ZIG_GLOBAL_CACHE_DIR": str(directory / "empty-caches/global"),
           "ZIG_LOCAL_CACHE_DIR": str(directory / "empty-caches/local")}
    built, out, err = support.execute([zig, "cc", "-std=c17", "-O2", source, "-o", executable],
                                      directory / "build", directory, os.environ, env, 300)
    require(built["exit_code"] == 0 and not built["timed_out"] and built["launch_error"] is None
            and not out and not err, "actual override witness compilation")
    positive = directory / "positive.marker"
    ran, out, err = support.execute([executable], directory / "positive", directory, os.environ,
                                    {"YAVO_VERIFY_TEST_MARKER": str(positive)}, 20)
    require(ran["exit_code"] == 0 and not ran["timed_out"] and ran["launch_error"] is None
            and not out and not err and positive.read_bytes() == b"invoked\n", "positive executable override witness")
    return executable, directory / "rejected.marker", {"source": support.identity(source),
        "binary": support.identity(executable), "build": built, "positive_run": ran,
        "positive_marker": support.identity(positive)}


def immutable_snapshot(binary, label, evidence_dir, receipt, save, environment):
    """Retain the original dependency-edit causality assertion and every artifact."""
    evidence_dir.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="immutable-project-", dir=evidence_dir))
    entry, dependency = directory / "main.yv", directory / "lib.yv"
    entry_bytes = b"use lib\nfn main() { println(lib.answer()) }\n"
    original = b"pub fn answer() -> int { return 7 }\n"
    changed = b"pub fn answer() -> int { return 8 }\n"
    entry.write_bytes(entry_bytes)
    dependency.write_bytes(original)
    expected = directory / "expected.txt"
    expected.write_bytes(b"7\n")
    environment = dict(environment)
    environment.pop("YAVO_CC", None)
    env = {"YAVO_HOME": environment["YAVO_HOME"], "YAVO_ALLOC_CHECK": "1",
           "YAVO_NO_CACHE": "1", "YAVO_NO_PCH": "1"}
    env.update(ZIG_GLOBAL_CACHE_DIR=str(directory / "empty-caches/global"),
               ZIG_LOCAL_CACHE_DIR=str(directory / "empty-caches/local"))

    def verify(name, flags):
        report_dir = directory / name
        command, out, err = support.execute(
            [binary, "verify", entry, "--json", "--output-dir", report_dir, *flags],
            directory / (name + "-command"), directory, environment, env, 300)
        require(command["exit_code"] == 5 and not command["timed_out"] and command["launch_error"] is None
                and err == b"", "immutable snapshot verify completion " + name)
        report = json.loads(out)
        path = Path(report["report_path"])
        require(path.resolve().is_relative_to(report_dir) and path.read_bytes() == out
                and report["schema"] == "yavo-verify/1" and report["overall"] == "not_verified",
                "immutable snapshot exact persisted report " + name)
        require(entry.read_bytes() == entry_bytes and report["inputs"]["source"] == digest(entry_bytes),
                "immutable entry bytes and identity " + name)
        checks = {c["id"]: c for c in report["checks"]}
        require(checks["build"]["status"] == "passed", "immutable snapshot build " + name)
        artifact(checks["build"])
        return command, report, checks, support.identity(path)

    first_command, first, checks, first_file = verify("first snapshot 雪", ["--expect-stdout", expected])
    tests = checks["tests"]
    require(tests["status"] == "passed" and tests["stdout"] == "7\n" and tests["stderr"] == ""
            and tests["exit_code"] == 0 and tests["artifact"] == checks["build"]["artifact"],
            "first immutable project actual execution")
    source_files = first["dependencies"]["source_files"]
    require([f["relative_path"] for f in source_files] == ["main.yv", "lib.yv"], "complete immutable project source inventory")
    snapshots = {}
    for source in source_files:
        path = Path(source["snapshot_path"])
        wanted = entry_bytes if source["relative_path"] == "main.yv" else original
        require(path.read_bytes() == wanted and source["bytes"] == len(wanted)
                and source["sha256"] == hashlib.sha256(wanted).hexdigest(), "snapshot source hash and bytes")
        snapshots[source["relative_path"]] = support.identity(path)
    dependency.write_bytes(changed)
    snapshot_entry = Path(snapshots["main.yv"]["path"])
    runs = []
    for mode in ("debug", "release"):
        argv = [binary, "run", snapshot_entry]
        if mode == "release":
            argv.append("--release")
        command, out, err = support.execute(argv, directory / ("snapshot-run-" + mode), directory, environment, env, 300)
        require(command["exit_code"] == 0 and not command["timed_out"] and command["launch_error"] is None
                and out == b"7\n" and err == b"", "original snapshot changed after original dependency edit: " + mode)
        runs.append({"mode": mode, "command": command})
    second_command, second, checks, second_file = verify("second", ["--no-run"])
    require(checks["tests"]["status"] == "not_run" and checks["tests"]["ran_on"] is None
            and first["inputs"]["project"] != second["inputs"]["project"]
            and first["inputs"]["dependencies"] != second["inputs"]["dependencies"]
            and first["inputs"]["source"] == second["inputs"]["source"], "dependency edit project identity causality")
    require(support.identity(Path(first_file["path"])) == first_file
            and all(support.identity(Path(item["path"])) == item for item in snapshots.values())
            and dependency.read_bytes() == changed and entry.read_bytes() == entry_bytes,
            "first report and source snapshot remain immutable")
    receipt.setdefault("immutable_project_snapshots", []).append({
        "producer": label, "directory": str(directory), "first_command": first_command,
        "first_report": first_file, "source_snapshots": snapshots, "snapshot_runs": runs,
        "second_command": second_command, "second_report": second_file,
        "original_dependency_sha256": hashlib.sha256(original).hexdigest(),
        "changed_dependency": support.identity(dependency), "entry": support.identity(entry),
        "project_changed": True, "dependencies_changed": True, "entry_unchanged": True})
    save()


def suite(binary, label, root, zig, receipt, save, evidence_dir=None):
    output = root / "reports with space" / "nested"
    app = root / "input file.yv"
    expected = root / "expected.bin"
    errors = root / "errors.bin"
    stdin = root / "stdin.bin"
    basic = b'fn main() { println("ok") }\n'
    app.write_bytes(basic)
    clean = dict(os.environ)
    clean.pop("YAVO_CC", None)
    clean["YAVO_HOME"] = str(zig.parent.parent.parent)

    def record(case):
        receipt["cases"].append({"producer": label, "case": case, "passed": True})
        save()
        print(f"{label}/{case}: passed", flush=True)

    def run(case, code, flags=(), *, env=None, json_mode=True):
        source = app.read_bytes()
        args = [binary, "verify", app, "--output-dir", output, *flags]
        if json_mode:
            args.append("--json")
        evidence_dir.mkdir(parents=True, exist_ok=True)
        raw_dir = Path(tempfile.mkdtemp(prefix=case + "-", dir=evidence_dir))
        command, out, err = support.execute(args, raw_dir / "command", root, clean,
                                            {"YAVO_HOME": clean["YAVO_HOME"], **(env or {})}, 900)
        require(not command["timed_out"] and command["launch_error"] is None, case + " process completion")
        receipt.setdefault("raw_commands", []).append({"producer": label, "case": case, "command": command,
                                                        "environment_removed_before_overrides": ["YAVO_CC"]})
        proc = subprocess.CompletedProcess(args, command["exit_code"], out, err)
        if evidence_dir is not None:
            evidence_dir.mkdir(parents=True, exist_ok=True)
            (evidence_dir / (case + ".stdout")).write_bytes(proc.stdout)
            (evidence_dir / (case + ".stderr")).write_bytes(proc.stderr)
        require(proc.returncode == code, f"{case}: exit {proc.returncode}, {proc.stderr[:600]!r}, {proc.stdout[-600:]!r}")
        if json_mode:
            raw = proc.stdout
        else:
            lines = proc.stdout.decode().splitlines()
            require(lines and lines[-1].startswith("report: "), "missing text report path")
            raw = Path(lines[-1][len("report: "):]).read_bytes()

        def unique_object(pairs):
            result = dict(pairs)
            require(len(result) == len(pairs), "duplicate JSON object key")
            return result

        report = json.loads(raw, object_pairs_hook=unique_object)
        path = Path(report["report_path"])
        require(path.resolve().is_relative_to(output) and path.name == "report.json", "incorrect report path")
        require(path.read_bytes() == raw and not path.with_suffix(".json.partial").exists(), "report was not published intact")
        require(report["schema"] == "yavo-verify/1" and report["exit_code"] == code, "schema/exit code")
        require(report["overall"] == {1: "failed", 5: "not_verified"}[code], "overall")
        require(report["inputs"]["source"] == digest(source) and app.read_bytes() == source, "source identity")
        checks = {item["id"]: item for item in report["checks"]}
        require(len(checks) == len(report["checks"]) == 8, "check inventory")
        require(checks["audit"]["required"] and checks["audit"]["status"] == "not_run", "audit evidence")
        require(set(report["policy"]["required"]) == {k for k, v in checks.items() if v["required"]}, "policy")
        return checks, report

    for args in ([], [app, "--available-runners", "test"], [app, "--timeout-ms", "0"],
                 [app, "--build-timeout-ms", "3600001"], [app, "--timeout-ms", "5x"], [app, "--target", "bogus"]):
        p = subprocess.run([binary, "verify", *args], cwd=root, env=clean, capture_output=True, timeout=20)
        require(p.returncode == 2 and not p.stdout, "invalid options accepted: " + repr(args))
    record("invalid-options")

    app.write_bytes(b"fn main() { unknownFunction() }\n")
    checks, report = run("frontend-error", 1)
    require(checks["front_end"]["status"] == "failed" and checks["build"]["status"] == "not_run", "frontend error")
    require(report["diagnostics"] and all(checks[key]["status"] == "not_run"
            and checks[key]["artifact"] is None and checks[key]["ran_on"] is None for key in ("build", "tests")),
            "frontend error leaves build and execution unperformed")
    record("frontend-error")

    app.write_bytes(b"\xff\x00")
    checks, report = run("invalid-utf8-source", 1)
    require(checks["front_end"]["status"] == "failed" and checks["toolchain"]["status"] == "not_run", "invalid source")
    require(report["diagnostics"]["diagnostics"][0]["code"] == "E0020" and
            report["diagnostics"]["source_sha256"] == digest(app.read_bytes())[7:], "invalid source diagnostic")
    record("invalid-utf8-source")

    app.write_bytes(basic)
    untrusted, marker, witness = override_witness(zig, evidence_dir)
    checks, _ = run("override", 5, env={"YAVO_CC": str(untrusted), "YAVO_VERIFY_TEST_MARKER": str(marker)})
    require(checks["toolchain"]["status"] == checks["build"]["status"] == "unsupported", "toolchain override")
    require(not marker.exists() and not marker.is_symlink(), "verify executed the real untrusted compiler")
    witness.update(producer=label, forbidden_marker=str(marker), forbidden_marker_absent=True)
    receipt.setdefault("override_witnesses", []).append(witness)
    record("override")

    for name, version in (("wrong-version", "0.0.0"), ("build-failure", driver.lock_version())):
        control = root / name
        control.mkdir()
        home = fake_backend(control, zig, version)
        checks, report = run(name, 1, env={"YAVO_HOME": str(home)})
        require(report["toolchain"]["actual_version"] == version and checks["tests"]["ran_on"] is None, name)
        if name == "wrong-version":
            require(checks["toolchain"]["status"] == "failed" and checks["build"]["status"] == "unsupported", name)
        else:
            require(checks["toolchain"]["status"] == "passed" and checks["build"]["exit_code"] == 23, name)
        record(name)

    # Exact original native_verification input, followed by the retained NUL matrix.
    app.write_bytes(b'use std/io\nfn main() {\n    let text = io.readAll() catch _ => "".toString()\n    print(text)\n}\n')
    historical_data = 'hello 中文\r\n'.encode()
    stdin.write_bytes(historical_data)
    expected.write_bytes(historical_data)
    errors.write_bytes(b'')
    checks, report = run("historical-native-assertions", 5,
                         ["--stdin", stdin, "--expect-stdout", expected, "--expect-stderr", errors])
    native_evidence(checks, report, historical_data, b'')
    record("historical-native-assertions")

    app.write_bytes(b'use std/io\nfn main() {\n    let value = io.readAll() catch _ { return }\n    print(value)\n    eprintln("err")\n}\n')
    data = "中文\0text\r\n".encode()
    stdin.write_bytes(data)
    expected.write_bytes(data)
    errors.write_bytes(b"err\n")
    flags = ["--stdin", stdin, "--expect-stdout", expected, "--expect-stderr", errors]
    checks, report = run("native-assertions", 5, flags)
    native_evidence(checks, report, data, b"err\n")
    record("native-assertions")
    expected.write_bytes(data + b"\xff")
    checks, _ = run("binary-mismatch", 1, flags)
    require(checks["build"]["status"] == "passed" and checks["tests"]["stdout_matches"] is False
            and checks["tests"]["exit_code"] == 0 and checks["tests"]["status"] == "failed"
            and checks["tests"]["timed_out"] is False, "binary mismatch")
    record("binary-mismatch")

    # A native helper emits malformed and incomplete UTF-8, including a NUL.
    # Bind the original bytes even when the report needs a lossy text preview.
    stream = root / ("byte-stream" + driver.EXE)
    cfile = root / "byte-stream.c"
    binary_data = bytes.fromhex("e2 82 41 00 80 f0 90 80")
    cfile.write_text("#include <stdio.h>\nint main(void) {\n"
                     "  const unsigned char data[] = {226, 130, 65, 0, 128, 240, 144, 128};\n"
                     "  return fwrite(data, 1, sizeof data, stdout) == sizeof data ? 0 : 1;\n}\n",
                     encoding="ascii")
    subprocess.run([zig, "cc", "-O2", cfile, "-o", stream], check=True, timeout=180)
    app.write_text('use std/{process, os}\nfn main() {\n    let args: Vec[String] = []\n'
                   '    let status = process.run(' + json.dumps(str(stream), ensure_ascii=False) +
                   ', args, false) catch _ { os.exit(1) }\n    os.exit(status)\n}\n', encoding="utf-8")
    expected.write_bytes(binary_data)
    checks, _ = run("binary-output", 5, ["--expect-stdout", expected])
    test = checks["tests"]
    require(test["stdout_matches"] and not test["stdout_valid_utf8"], "binary assertion")
    require(test["stdout"] == binary_data.decode("utf-8", "replace") and
            test["stdout_sha256"] == digest(binary_data), "lossy preview or full hash differs")
    record("binary-output")

    app.write_bytes(b'fn main() { while true {} }\n')
    checks, _ = run("timeout", 1, ["--timeout-ms", "150"])
    require(checks["build"]["status"] == "passed" and checks["tests"]["timed_out"] is True
            and checks["tests"]["status"] == "timeout" and checks["tests"]["exit_code"] is None, "run timeout")
    record("timeout")

    app.write_bytes(b'fn main() { panic("expected failure") }\n')
    checks, _ = run("panic-is-failed-tests", 1)
    require(checks["build"]["status"] == "passed" and checks["tests"]["status"] == "failed"
            and checks["tests"]["exit_code"] == 101 and checks["tests"]["timed_out"] is False,
            "panic cannot be reported as passed tests")
    artifact(checks["tests"])
    record("panic-is-failed-tests")

    app.write_bytes(b'use std/fs\nfn main() { fs.writeText("ran", "yes") catch _ { return } }\n')
    checks, _ = run("no-run", 5, ["--no-run", "--sanitize"], json_mode=False)
    require(checks["build"]["status"] == "passed", "no-run still builds the program")
    artifact(checks["build"])
    require(not (root / "ran").exists() and checks["tests"]["ran_on"] is None, "no-run executed the app")
    require(all(checks[k]["status"] == "not_run" for k in ("tests", "address-undefined", "thread")), "no-run probes")
    record("no-run")

    app.write_bytes(basic)
    cross = "x86_64-linux-musl" if os.name == "nt" else "x86_64-windows-gnu"
    checks, _ = run("cross-target", 5, ["--target", cross])
    require(checks["build"]["status"] == "passed" and checks["build"]["target"] == cross
            and isinstance(checks["build"]["ran_on"], str)
            and checks["build"]["ran_on"].startswith(driver.host_key()) and checks["build"]["ran_on"] != cross,
            "actual cross-build target and native runner")
    require(artifact(checks["build"]).startswith(b"\x7fELF" if os.name == "nt" else b"MZ"), "foreign artifact")
    require(checks["tests"]["status"] == "not_run" and checks["tests"]["ran_on"] is None
            and checks["tests"]["target"] == cross and checks["tests"]["artifact"] == checks["build"]["artifact"], "foreign run claim")
    record("cross-target")

    (root / "helper.yv").write_bytes(b'pub fn value() -> int { return 37 }\n')
    app.write_bytes(b'use helper\nfn main() { println(helper.value()) }\n')
    checks, report = run("module-reproducibility", 5, ["--reproducible", "--build-timeout-ms", "300000"])
    rep = checks["reproducibility"]
    require(rep["status"] == "passed" and rep["cache_bypassed"] and rep["generated_c_identical"], "reproducibility")
    require(rep["frontend_processes_attempted"] == rep["backend_builds_attempted"] == len(rep["builds"]) == 2, "independent builds")
    binaries = [artifact(row["backend"]) for row in rep["builds"]]
    require(binaries[0] == binaries[1] and len(set(rep["hashes"])) == 1, "independent artifacts differ")
    require(len(report["dependencies"]["source_files"]) == 2, "module snapshots")
    record("module-reproducibility")

    immutable_snapshot(binary, label, evidence_dir / "snapshot-evidence", receipt, save, clean)
    record("immutable-project-snapshot")

    app.write_bytes(basic)
    checks, _ = run("pinned-sanitizers", 5, ["--sanitize", "--build-timeout-ms", "300000"])
    for key, tools in (("thread", ["thread"]), ("address-undefined", ["address", "undefined"])):
        item = checks[key]
        sanitizer_evidence(item, tools)
    receipt.setdefault("sanitizer_profiles", {})[label] = {k: checks[k]["status"] for k in ("thread", "address-undefined")}
    record("pinned-sanitizers")

    if sys.platform == "linux" and driver.host_key() == "x86_64-linux":
        checks, _ = run("foreign-target-sanitizer-separation", 5,
                        ["--target", "x86_64-windows-gnu", "--sanitize", "--build-timeout-ms", "300000"])
        foreign = checks["build"]
        foreign_bytes = artifact(foreign)
        require(foreign["status"] == "passed" and foreign["target"] == "x86_64-windows-gnu"
                and foreign_bytes.startswith(b"MZ"), "actual foreign release artifact")
        tests = checks["tests"]
        require(tests["status"] == "not_run" and tests["ran_on"] is None
                and tests["target"] == foreign["target"] and tests["artifact"] == foreign["artifact"],
                "Linux sanitizers cannot supply Windows execution evidence")
        for key, tools in (("thread", ["thread"]), ("address-undefined", ["address", "undefined"])):
            item = checks[key]
            sanitizer_evidence(item, tools)
            require(item["required"] and item["target"] == "x86_64-linux-gnu" and item["tools"] == tools,
                    "separate native sanitizer profile identity")
            if item["status"] == "passed":
                require(item["demonstrated_tools"] == tools and len(item["capability_probes"]) == len(tools)
                        and all(p["status"] == "passed" and p["run"]["expected_defect_detected"] for p in item["capability_probes"])
                        and item["ran_on"] == "x86_64-linux-gnu" and item["artifact"] != foreign["artifact"]
                        and artifact(item) != foreign_bytes, "foreign artifact reused as native sanitizer evidence")
            else:
                require(item["status"] == "unsupported" and item["reason"]
                        and item.get("artifact") is None and item.get("build") is None, "missing capability fabricated an application artifact")
        record("foreign-target-sanitizer-separation")

    app.write_bytes(('fn main() {\n for i in 0..4097 { print("' + 'x' * 1024 + '") }\n}\n').encode())
    expected.write_bytes(b"x" * (4 << 20))
    checks, _ = run("truncated-output", 1, ["--expect-stdout", expected])
    test = checks["tests"]
    require(test["status"] == "failed" and test["exit_code"] == 0 and test["timed_out"] is False
            and len(test["stdout"].encode("utf-8")) == (4 << 20), "exact truncated preview limit")
    require(test["stdout_truncated"] and test["stdout_matches"] is None, "truncated prefix accepted")
    require(test["stdout_bytes"] == 4097 * 1024 and test["stdout_sha256"] == digest(b"x" * (4097 * 1024)), "full stream hash")
    record("truncated-output")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--candidate", type=Path)
    mode.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--output", type=Path, default=driver.ROOT / "compiler/target/ci/selfhost-verify")
    args = parser.parse_args()
    args.output = args.output.resolve()
    bound = {}
    receipt = {"schema": "yavo-selfhost-verify/1", "status": "running", "cases": []}
    def save():
        driver.save(args.output / "receipt.json", receipt)
    try:
        for path in (Path(__file__), Path(support.__file__), driver.ROOT / "tools/ci/windows_support.py"):
            driver.bind(bound, path)
        if args.candidate:
            producers = [("candidate", args.candidate.resolve())]
            zig = driver.installed_zig(driver.lock_version())
        else:
            producers, bootstrap = driver.bootstrap_drivers(args.bootstrap_output, bound)
            receipt["bootstrap"] = bootstrap
            zig = Path(bootstrap["zig"]["path"])
        receipt["producers"] = {label: driver.bind(bound, binary) for label, binary in producers}
        subprocess.run([sys.executable, driver.ROOT / "tools/ci/selfhost_verify_system.py",
                        *(binary for _, binary in producers)], check=True)
        for label, binary in producers:
            if sys.platform == "linux":
                subprocess.run([sys.executable, driver.ROOT / "tools/ci/selfhost_verify_sanitizers.py", binary], check=True)
            with tempfile.TemporaryDirectory(prefix="yv-v88-") as temp:
                suite(binary, label, Path(temp).resolve(), zig, receipt, save, args.output / label)
        require(all(driver.digest(path) == sha for path, sha in bound.items()), "bootstrap inputs changed")
        receipt["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as error:
        receipt.update(status="failed", error=repr(error))
        raise
    finally:
        save()


if __name__ == "__main__":
    main()

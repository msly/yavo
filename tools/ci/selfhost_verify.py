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


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def artifact(check):
    raw = Path(check["artifact_path"]).read_bytes()
    require(digest(raw) == check["artifact"], "artifact hash differs for " + check["artifact_path"])
    return raw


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
        proc = subprocess.run(args, cwd=root, env={**clean, **(env or {})}, capture_output=True, timeout=900)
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
    require(checks["tests"]["ran_on"] is None and report["diagnostics"], "frontend diagnostics")
    record("frontend-error")

    app.write_bytes(b"\xff\x00")
    checks, report = run("invalid-utf8-source", 1)
    require(checks["front_end"]["status"] == "failed" and checks["toolchain"]["status"] == "not_run", "invalid source")
    require(report["diagnostics"]["diagnostics"][0]["code"] == "E0020" and
            report["diagnostics"]["source_sha256"] == digest(app.read_bytes())[7:], "invalid source diagnostic")
    record("invalid-utf8-source")

    app.write_bytes(basic)
    checks, _ = run("override", 5, env={"YAVO_CC": "untrusted"})
    require(checks["toolchain"]["status"] == checks["build"]["status"] == "unsupported", "toolchain override")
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

    app.write_bytes(b'use std/io\nfn main() {\n    let value = io.readAll() catch _ { return }\n    print(value)\n    eprintln("err")\n}\n')
    data = "中文\0text\r\n".encode()
    stdin.write_bytes(data)
    expected.write_bytes(data)
    errors.write_bytes(b"err\n")
    flags = ["--stdin", stdin, "--expect-stdout", expected, "--expect-stderr", errors]
    checks, report = run("native-assertions", 5, flags)
    require(checks["toolchain"]["status"] == "passed" and checks["build"]["status"] == "passed", "native compile")
    artifact(checks["build"])
    test = checks["tests"]
    require(test["status"] == "passed" and test["stdout_matches"] and test["stderr_matches"], "native run")
    require(test["artifact"] == checks["build"]["artifact"] and test["artifact_unchanged"], "artifact binding")
    require(test["stdout_sha256"] == digest(data) and test["stderr_sha256"] == digest(b"err\n"), "stream hashes")
    require(report["inputs"]["stdin"] == digest(data) and report["inputs"]["expected_stdout"] == digest(data), "assertion hashes")
    require(checks["reproducibility"]["status"] == "not_run", "unrequested reproducibility")
    record("native-assertions")
    expected.write_bytes(data + b"\xff")
    checks, _ = run("binary-mismatch", 1, flags)
    require(checks["tests"]["stdout_matches"] is False and checks["tests"]["exit_code"] == 0, "binary mismatch")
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
    require(checks["tests"]["timed_out"] and checks["tests"]["status"] == "timeout", "run timeout")
    record("timeout")

    app.write_bytes(b'use std/fs\nfn main() { fs.writeText("ran", "yes") catch _ { return } }\n')
    checks, _ = run("no-run", 5, ["--no-run", "--sanitize"], json_mode=False)
    require(not (root / "ran").exists() and checks["tests"]["ran_on"] is None, "no-run executed the app")
    require(all(checks[k]["status"] == "not_run" for k in ("tests", "address-undefined", "thread")), "no-run probes")
    record("no-run")

    app.write_bytes(basic)
    cross = "x86_64-linux-musl" if os.name == "nt" else "x86_64-windows-gnu"
    checks, _ = run("cross-target", 5, ["--target", cross])
    require(artifact(checks["build"]).startswith(b"\x7fELF" if os.name == "nt" else b"MZ"), "foreign artifact")
    require(checks["tests"]["status"] == "not_run" and checks["tests"]["ran_on"] is None, "foreign run claim")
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

    app.write_bytes(basic)
    checks, _ = run("pinned-sanitizers", 5, ["--sanitize", "--build-timeout-ms", "300000"])
    for key, tools in (("thread", ["thread"]), ("address-undefined", ["address", "undefined"])):
        item = checks[key]
        require(item["required"] and item["tools"] == tools and item["status"] in ("unsupported", "passed"), key)
        if item["status"] == "passed":
            require(item["demonstrated_tools"] == tools and len(item["capability_probes"]) == len(tools), "probe inventory")
            for probe in item["capability_probes"]:
                require(probe["status"] == "passed" and probe["run"]["expected_defect_detected"], "missing detection")
            artifact(item)
        else:
            require(item["reason"] and item.get("artifact") is None and item.get("build") is None, "unsupported evidence")
    receipt.setdefault("sanitizer_profiles", {})[label] = {k: checks[k]["status"] for k in ("thread", "address-undefined")}
    record("pinned-sanitizers")

    app.write_bytes(('fn main() {\n for i in 0..4097 { print("' + 'x' * 1024 + '") }\n}\n').encode())
    expected.write_bytes(b"x" * (4 << 20))
    checks, _ = run("truncated-output", 1, ["--expect-stdout", expected])
    test = checks["tests"]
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
    bound = {}
    receipt = {"schema": "yavo-selfhost-verify/1", "status": "running", "cases": []}
    def save():
        driver.save(args.output / "receipt.json", receipt)
    try:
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

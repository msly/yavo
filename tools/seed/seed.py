#!/usr/bin/env python3
"""Build the Yavo compiler from the committed C seed using only the locked Zig.

No Rust is involved: the seed (`selfhost/seed/yavo-selfhost.c`) is the C that the
Yavo-written compiler emits for its own sources. This script

  1. verifies the seed, the runtime header and the recorded source hashes,
  2. installs the pinned Zig from compiler/toolchain.lock if it is missing,
  3. builds S0 from the seed, lets S0 emit C (c1) from the sources, builds S1 from c1,
     lets S1 emit C (c2), builds S2 from c2, and requires c1 == c2 and S1 == S2,
  4. reports whether c1 equals the committed seed (the seed is "current"),
  5. smoke-tests S1 (check/run/build, and rebuilding the compiler with its own driver).

Commands: build (default), check (fast hash check, no build), update (rewrite the seed).
Every child process runs with a PATH from which any directory containing cargo, rustc or
rustup was removed; the receipt records what was removed. Python's standard library only.

The emitted C embeds the source paths exactly as given on the command line, so the
protocol is fixed: copy the module files into one directory, run the compiler with that
directory as the working directory and `emit-c main.yv -o <output>`.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SELFHOST = ROOT / "selfhost"
SEED_DIR = SELFHOST / "seed"
SEED_C = SEED_DIR / "yavo-selfhost.c"
SEED_JSON = SEED_DIR / "SEED.json"
RUNTIME_HEADER = ROOT / "compiler" / "runtime" / "yavo_rt.h"
LOCK = ROOT / "compiler" / "toolchain.lock"
EXE = ".exe" if os.name == "nt" else ""
ENTRY = "main.yv"
CC_FLAGS = ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s"]
RUST_TOOLS = ("cargo", "rustc", "rustup")
SCHEMA = "yavo-seed/1"

HELLO = 'fn main() {\n    println("hello from the seed")\n}\n'

# Rust-free application smoke: (example directory, arguments, expected stdout fragment).
APPS = [
    ("test-summary", ["experiments/coldstart-2026-11-21-r4/evidence/yavo-verification.log"],
     "\t18\t0\t0\t4\t0\tok"),
    ("csv-check", ["--help"], "Usage: yavo-csv-check"),
    ("dep-index", ["--help"], "Usage: yavo-dep-index"),
]


class SeedError(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def compiler_parts() -> list[str]:
    """The module list has one authority: selfhost/bootstrap.py."""
    spec = importlib.util.spec_from_file_location("selfhost_bootstrap", SELFHOST / "bootstrap.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return list(module.COMPILER_PARTS)


# ---- locked Zig -----------------------------------------------------------------------------

def host_key() -> str:
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}.get(
        platform.machine().lower())
    system = {"linux": "linux", "darwin": "macos", "win32": "windows"}.get(sys.platform)
    if arch is None or system is None:
        raise SeedError("unsupported host; pass --zig for the locked Zig executable")
    return arch + "-" + system


def parse_lock(text: str) -> tuple[str, dict[str, tuple[str, str]]]:
    version = ""
    entries: dict[str, tuple[str, str]] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if key == "zig_version":
            version = value
        elif " " in value:
            url, sha = value.split(None, 1)
            entries[key] = (url.strip(), sha.strip())
    if not version:
        raise SeedError("toolchain.lock has no zig_version")
    return version, entries


def yavo_home() -> Path:
    if "YAVO_HOME" in os.environ:
        return Path(os.environ["YAVO_HOME"])
    return Path.home() / ".yavo"


def zig_location(home: Path, version: str) -> Path:
    return home / "toolchains" / ("zig-" + host_key() + "-" + version) / ("zig" + EXE)


def download(url: str, destination: Path, attempts: int = 3) -> None:
    last = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=120) as response, destination.open("wb") as out:
                shutil.copyfileobj(response, out)
            return
        except OSError as error:
            last = error
            time.sleep(2 * (attempt + 1))
    raise SeedError("download failed: " + url + ": " + str(last))


def install_zig(home: Path) -> Path:
    version, entries = parse_lock(LOCK.read_text(encoding="utf-8"))
    key = host_key()
    if key not in entries:
        raise SeedError("no pinned toolchain for host `" + key + "` in toolchain.lock")
    url, expected = entries[key]
    target = zig_location(home, version)
    if target.is_file():
        return target
    root = target.parent.parent
    root.mkdir(parents=True, exist_ok=True)
    archive = root / (url.rsplit("/", 1)[-1] + ".partial")
    print("downloading " + url, flush=True)
    download(url, archive)
    actual = sha256_file(archive)
    if actual.lower() != expected.lower():
        archive.unlink(missing_ok=True)
        raise SeedError("checksum mismatch for " + url + "\n  expected " + expected + "\n  actual   " + actual)
    try:
        if url.endswith(".zip"):
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(root)
        else:
            with tarfile.open(archive, "r:*") as bundle:
                if hasattr(tarfile, "data_filter"):
                    bundle.extractall(root, filter="data")
                else:
                    bundle.extractall(root)
    finally:
        archive.unlink(missing_ok=True)
    if not target.is_file():
        raise SeedError("extracting the archive did not produce " + str(target))
    return target


# ---- hermetic environment -------------------------------------------------------------------

def rust_free_environment(base: dict[str, str] | None = None) -> tuple[dict[str, str], dict]:
    """Environment whose PATH has no directory that provides cargo, rustc or rustup."""
    environment = dict(os.environ if base is None else base)
    path_key = next((key for key in environment if key.upper() == "PATH"), "PATH")
    kept, removed = [], []
    for entry in environment.get(path_key, "").split(os.pathsep):
        if not entry:
            continue
        directory = Path(entry)
        provides = [tool for tool in RUST_TOOLS
                    if any((directory / (tool + suffix)).is_file() for suffix in ("", ".exe", ".cmd", ".bat"))]
        if provides:
            removed.append({"entry": entry, "provides": provides})
        else:
            kept.append(entry)
    environment[path_key] = os.pathsep.join(kept)
    for key in list(environment):
        if key.upper() in ("RUSTUP_HOME", "CARGO_HOME", "RUSTUP_TOOLCHAIN", "CARGO_TARGET_DIR", "RUSTC"):
            environment.pop(key)
    found = {tool: shutil.which(tool, path=environment[path_key]) for tool in RUST_TOOLS}
    if any(found.values()):
        raise SeedError("a Rust tool is still reachable after scrubbing PATH: " + repr(found))
    return environment, {"removed_path_entries": removed, "reachable_after_scrub": found}


# ---- command execution ----------------------------------------------------------------------

class Runner:
    def __init__(self, environment: dict[str, str]):
        self.environment = environment
        self.steps: list[dict] = []

    def run(self, label: str, argv, cwd: Path | None = None, timeout: int = 600,
            environment: dict[str, str] | None = None, expect: int | None = 0) -> subprocess.CompletedProcess:
        argv = [str(item) for item in argv]
        print("RUN " + label + ": " + " ".join(argv), flush=True)
        started = time.monotonic()
        try:
            process = subprocess.run(argv, cwd=cwd, env=environment or self.environment,
                                     stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
            code, out, err, timed_out = process.returncode, process.stdout, process.stderr, False
        except subprocess.TimeoutExpired as error:
            code, out, err, timed_out = 124, error.stdout or b"", error.stderr or b"", True
        except OSError as error:
            code, out, err, timed_out = 127, b"", str(error).encode(), False
        seconds = round(time.monotonic() - started, 3)
        self.steps.append({"label": label, "argv": argv, "cwd": None if cwd is None else str(cwd),
                           "exit_code": code, "timed_out": timed_out, "seconds": seconds,
                           "stdout_sha256": sha256_bytes(out), "stderr_sha256": sha256_bytes(err),
                           "stderr_tail": err[-400:].decode("utf-8", "replace")})
        if expect is not None and (code != expect or timed_out):
            sys.stderr.write(err.decode("utf-8", "replace")[-4000:])
            raise SeedError("step failed: " + label + " (exit " + str(code) + (", timed out" if timed_out else "") + ")")
        return subprocess.CompletedProcess(argv, code, out, err)


# ---- seed bookkeeping -----------------------------------------------------------------------

def source_records(parts: list[str], directory: Path = SELFHOST) -> list[dict]:
    return [{"file": part, "sha256": sha256_file(directory / part)} for part in parts]


def load_record() -> dict:
    if not SEED_JSON.is_file() or not SEED_C.is_file():
        raise SeedError("selfhost/seed is missing; run `update --from-compiler <yavo-selfhost>` once")
    record = json.loads(SEED_JSON.read_text(encoding="utf-8"))
    if record.get("schema") != SCHEMA:
        raise SeedError("unknown seed record schema")
    return record


def verify_record(record: dict, parts: list[str]) -> dict:
    """Compare the seed record with the files in the checkout; no build."""
    problems = []
    if sha256_file(SEED_C) != record["seed"]["sha256"] or SEED_C.stat().st_size != record["seed"]["bytes"]:
        problems.append("seed C differs from SEED.json")
    if sha256_file(RUNTIME_HEADER) != record["runtime_header"]["sha256"]:
        problems.append("compiler/runtime/yavo_rt.h differs from the runtime the seed was made with")
    recorded = {item["file"]: item["sha256"] for item in record["sources"]}
    current = {item["file"]: item["sha256"] for item in source_records(parts)}
    if list(recorded) != list(current):
        problems.append("the compiler module list differs from SEED.json")
    for name in current:
        if name in recorded and recorded[name] != current[name]:
            problems.append("selfhost/" + name + " changed since the seed was made")
    version, _ = parse_lock(LOCK.read_text(encoding="utf-8"))
    if record["zig_version"] != version:
        problems.append("zig version in toolchain.lock differs from SEED.json")
    return {"current": not problems, "problems": problems}


def write_record(c1: Path, sources: list[dict], runtime_hash: str, version: str, extra: dict) -> None:
    data = c1.read_bytes()
    SEED_DIR.mkdir(parents=True, exist_ok=True)
    SEED_C.write_bytes(data)
    record = {
        "schema": SCHEMA,
        "seed": {"path": "selfhost/seed/yavo-selfhost.c", "bytes": len(data), "sha256": sha256_bytes(data)},
        "entry": ENTRY,
        "protocol": ("copy the module files unchanged into one directory; run the compiler with that "
                     "directory as the working directory: emit-c main.yv -o <output>"),
        "sources": sources,
        "runtime_header": {"path": "compiler/runtime/yavo_rt.h", "sha256": runtime_hash},
        "zig_version": version,
        "cc_flags": CC_FLAGS,
        "fixed_point": extra,
    }
    SEED_JSON.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")


# ---- build ----------------------------------------------------------------------------------

def assemble(parts: list[str], directory: Path) -> None:
    directory.mkdir(parents=True)
    for part in parts:
        shutil.copyfile(SELFHOST / part, directory / part)
        if (directory / part).read_bytes() != (SELFHOST / part).read_bytes():
            raise SeedError("copied module differs from source: " + part)


def build(args) -> int:
    parts = compiler_parts()
    environment, hermetic = rust_free_environment()
    runner = Runner(environment)
    home = yavo_home()
    zig = args.zig.resolve() if args.zig else install_zig(home)
    if not zig.is_file():
        raise SeedError("zig executable not found: " + str(zig))
    zig_version = runner.run("zig-version", [zig, "version"]).stdout.decode().strip()
    expected_version, _ = parse_lock(LOCK.read_text(encoding="utf-8"))
    if zig_version != expected_version:
        raise SeedError("zig reports " + zig_version + " but toolchain.lock pins " + expected_version)

    seed_state = {"current": None, "problems": []}
    external = args.from_compiler
    if external is None:
        record = load_record()
        seed_state = verify_record(record, parts)
        if sha256_file(SEED_C) != record["seed"]["sha256"]:
            raise SeedError("seed C differs from SEED.json; refusing to build from an unverified seed")
        if sha256_file(RUNTIME_HEADER) != record["runtime_header"]["sha256"]:
            raise SeedError("runtime header differs from the one the seed was made with")

    work_parent = args.work.resolve() if args.work else Path(tempfile.mkdtemp(prefix="yavo-seed-"))
    work = work_parent / "run"
    if work.exists():
        raise SeedError("work directory already exists: " + str(work))
    work.mkdir(parents=True)
    source = work / "src"
    assemble(parts, source)
    compiled_sources = source_records(parts, source)
    include = work / "include"
    include.mkdir()
    header = include / RUNTIME_HEADER.name
    shutil.copyfile(RUNTIME_HEADER, header)
    runtime_hash = sha256_file(header)
    if external is None and runtime_hash != record["runtime_header"]["sha256"]:
        raise SeedError("runtime changed while preparing the seed build")

    # Zig cc normally tunes for the build host, even for a redistributable seed.
    # A Linux x64 build must not inherit the CI runner's optional ISA extensions.
    cc_flags = [*CC_FLAGS, "-mcpu=baseline"] if host_key() == "x86_64-linux" else CC_FLAGS

    def compile_c(label: str, c_file: Path, output: Path) -> None:
        output.parent.mkdir(parents=True, exist_ok=True)
        runner.run(label, [zig, "cc", *cc_flags, "-I", include, c_file, "-o", output],
                   timeout=900)

    def emit(label: str, compiler: Path, output: Path) -> None:
        output.parent.mkdir(parents=True, exist_ok=True)
        runner.run(label, [compiler, "emit-c", ENTRY, "-o", output], cwd=source, timeout=300)

    if external is None:
        s0 = work / "s0" / ("yavo-selfhost" + EXE)
        compile_c("build-s0-from-seed", SEED_C, s0)
    else:
        s0 = external.resolve()
    c1 = work / "c1" / "yavo-selfhost.c"
    emit("s0-emit-c1", s0, c1)
    s1 = work / "s1" / ("yavo-selfhost" + EXE)
    compile_c("build-s1", c1, s1)
    c2 = work / "c2" / "yavo-selfhost.c"
    emit("s1-emit-c2", s1, c2)
    s2 = work / "s2" / ("yavo-selfhost" + EXE)
    compile_c("build-s2", c2, s2)

    fixed_c = c1.read_bytes() == c2.read_bytes()
    fixed_binary = sha256_file(s1) == sha256_file(s2)
    seed_equals = SEED_C.is_file() and c1.read_bytes() == SEED_C.read_bytes()
    checks = {"c1_equals_c2": fixed_c, "s1_equals_s2": fixed_binary}

    # Smoke tests with S1: front-end check, ordinary run, and rebuilding the compiler with its
    # own build driver (needs the locked Zig under YAVO_HOME with the standard layout).
    smoke_environment = dict(environment)
    smoke_environment["YAVO_HOME"] = str(zig.parent.parent.parent)
    layout_ok = zig == zig_location(Path(smoke_environment["YAVO_HOME"]), expected_version)
    if layout_ok:
        hello_dir = work / "hello"
        hello_dir.mkdir()
        (hello_dir / "hello.yv").write_text(HELLO, encoding="utf-8")
        runner.run("s1-check-hello", [s1, "check", "hello.yv"], cwd=hello_dir, environment=smoke_environment)
        ran = runner.run("s1-run-hello", [s1, "run", "hello.yv", "--release"], cwd=hello_dir,
                         environment=smoke_environment, timeout=300)
        checks["s1_run_hello"] = ran.stdout.decode("utf-8", "replace").strip() == "hello from the seed"
        rebuilt = work / "s3" / ("yavo-selfhost" + EXE)
        rebuilt.parent.mkdir()
        runner.run("s1-build-compiler-with-driver", [s1, "build", ENTRY, "--release", "-o", rebuilt],
                   cwd=source, environment=smoke_environment, timeout=900)
        c3 = work / "c3" / "yavo-selfhost.c"
        emit("driver-built-compiler-emits-c3", rebuilt, c3)
        checks["driver_built_compiler_reproduces_c1"] = c3.read_bytes() == c1.read_bytes()
        if args.with_apps:
            for name, app_args, expected in APPS:
                app_dir = work / "apps" / name
                app_dir.mkdir(parents=True)
                app = app_dir / (name + EXE)
                runner.run("s1-build-" + name, [s1, "build", "examples/" + name + "/main.yv", "--release",
                                                 "-o", app], cwd=ROOT, environment=smoke_environment,
                           timeout=900)
                ran = runner.run("run-" + name, [app, *app_args], cwd=ROOT, environment=smoke_environment,
                                 timeout=60)
                checks["app_" + name.replace("-", "_")] = expected in ran.stdout.decode("utf-8", "replace")
    else:
        checks["smoke_skipped_zig_not_in_standard_layout"] = True

    if args.command == "update":
        checks["compiled_inputs_unchanged"] = (
            source_records(compiler_parts()) == compiled_sources and sha256_file(RUNTIME_HEADER) == runtime_hash
        )
    passed = fixed_c and fixed_binary and all(
        value for key, value in checks.items() if not key.startswith("smoke_skipped"))
    if args.require_current and external is None and not seed_equals:
        passed = False

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    receipt = {
        "schema": "yavo-seed-build/1",
        "passed": passed,
        "host": {"key": host_key(), "platform": platform.platform(), "python": platform.python_version()},
        "zig": {"path": str(zig), "version": zig_version, "sha256": sha256_file(zig)},
        "rust_hidden": hermetic,
        "bootstrapped_from": "external compiler" if external else "committed seed",
        "seed": {"sha256": sha256_file(SEED_C) if SEED_C.is_file() else None},
        "seed_check": seed_state,
        "seed_current": seed_equals,
        "c1": {"bytes": c1.stat().st_size, "sha256": sha256_file(c1)},
        "c2": {"bytes": c2.stat().st_size, "sha256": sha256_file(c2)},
        "s1_sha256": sha256_file(s1), "s2_sha256": sha256_file(s2),
        "checks": checks, "steps": runner.steps,
    }
    (output / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")
    if passed:
        for name in ("yavo-selfhost", "yavo"):
            shutil.copyfile(s1, output / (name + EXE))
            os.chmod(output / (name + EXE), 0o755)
        print("fixed point reached; compiler written to " + str(output / ("yavo" + EXE)))
    if not seed_equals:
        print("note: the sources no longer match the committed seed; run `update` and commit the new seed")

    if args.command == "update":
        if not checks["compiled_inputs_unchanged"]:
            raise SeedError("refusing to update the seed: compiler inputs changed during the build")
        if not passed:
            raise SeedError("refusing to update the seed: validation failed")
        write_record(c1, compiled_sources, runtime_hash, expected_version, {"c_sha256": sha256_file(c1), "host": host_key()})
        print("seed updated: " + str(SEED_C))
    if not args.keep_work:
        shutil.rmtree(work_parent, ignore_errors=True)
    return 0 if passed else 1


def check(args) -> int:
    parts = compiler_parts()
    state = verify_record(load_record(), parts)
    print(json.dumps(state, indent=2))
    return 0 if state["current"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", nargs="?", default="build",
                        choices=["build", "check", "update", "install-zig"])
    parser.add_argument("--zig", type=Path, help="use this Zig instead of the pinned install in YAVO_HOME")
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "seed")
    parser.add_argument("--work", type=Path, help="parent of a fresh work directory (default: a temp dir)")
    parser.add_argument("--keep-work", action="store_true")
    parser.add_argument("--with-apps", action="store_true",
                        help="also build and run the three example applications with the new compiler")
    parser.add_argument("--require-current", action="store_true",
                        help="fail unless the sources reproduce the committed seed byte for byte")
    parser.add_argument("--from-compiler", type=Path,
                        help="start from this existing Yavo compiler instead of the seed (first seed, or recovery)")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            return check(args)
        if args.command == "install-zig":
            print(install_zig(yavo_home()))
            return 0
        if args.command == "update" and args.from_compiler is None and not SEED_C.is_file():
            raise SeedError("no seed yet; pass --from-compiler <yavo-selfhost>")
        return build(args)
    except SeedError as error:
        print("error: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

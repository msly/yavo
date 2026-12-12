"""Prime Zig's own host cache with no project input. Only the CI action uses snapshots."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import seed

FLAGS = {"release": ["-O2", "-s"], "debug": ["-O0", "-g"]}
SOURCE = b"int main(void) { return 0; }\n"
SCHEMA = "yavo-zig-runtime/1"


def toolchain():
    version, _ = seed.parse_lock(seed.LOCK.read_text(encoding="utf-8"))
    zig = seed.zig_location(seed.yavo_home(), version).resolve()
    if not zig.is_file():
        raise seed.SeedError("run tools/seed/seed.py install-zig first")
    if (
        subprocess.check_output([zig, "version"], timeout=30).decode().strip()
        != version
    ):
        raise seed.SeedError("installed Zig differs from compiler/toolchain.lock")
    return zig


def warm(zig, modes, environment):
    # Keep the driver's global-cache selection. Local entries and outputs are disposable.
    with tempfile.TemporaryDirectory(prefix="yavo-warm-") as tmp:
        work = Path(tmp)
        (work / "empty.c").write_bytes(SOURCE)
        env = dict(environment, ZIG_LOCAL_CACHE_DIR=str(work / "local"))
        for key in ("ZIG_GLOBAL_CACHE_DIR", "XDG_CACHE_HOME", "ZIG_LIB_DIR"):
            if env.get(key):
                env[key] = os.path.abspath(env[key])
        for mode in modes:
            output = work / (mode + seed.EXE)
            cmd = [
                zig,
                "cc",
                "-std=c17",
                "-fno-strict-aliasing",
                *FLAGS[mode],
                "empty.c",
                "-o",
                output,
            ]
            subprocess.run(cmd, env=env, cwd=work, check=True, timeout=480)
            subprocess.run([output], env=env, cwd=work, check=True, timeout=30)


def native_digest(zig):
    # The locked Zig prints its detected triple, CPU model and enabled features
    # in the native section of "targets". Hash bytes, independent of the text format.
    targets = subprocess.check_output([zig, "targets"], timeout=30)
    if not targets.strip():
        raise seed.SeedError("Zig reported no targets")
    return hashlib.sha256(targets).hexdigest()


def identity(zig):
    return {
        "schema": SCHEMA,
        "host": seed.host_key(),
        "native": native_digest(zig),
        "zig": seed.sha256_file(zig),
        "lock": seed.sha256_file(seed.LOCK),
        "recipe": seed.sha256_file(Path(__file__)),
        "image": os.environ.get("ImageOS", ""),
        "modes": list(FLAGS),
    }


def check_path(path):
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError("link in runtime snapshot")


def inventory(directory):
    check_path(directory)
    if not directory.is_dir():
        raise ValueError("missing Zig global directory")
    files = {}

    # Fail on inaccessible subdirectories rather than silently omitting them.
    def visit(parent):
        for p in parent.iterdir():
            check_path(p)
            if p.is_dir():
                visit(p)
            elif p.is_file():
                files[p.relative_to(directory).as_posix()] = [
                    p.stat().st_size,
                    seed.sha256_file(p),
                ]
            else:
                raise ValueError("unexpected file type in runtime snapshot")

    visit(directory)
    if not files:
        raise ValueError("empty Zig global directory")
    return files


def manifest(directory, context):
    files = inventory(directory)
    encoded = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    return {
        "context": context,
        "files": len(files),
        "bytes": sum(info[0] for info in files.values()),
        "sha256": hashlib.sha256(encoded).hexdigest(),
    }


def validate(root, context):
    check_path(root)
    note = root / "snapshot.json"
    check_path(note)
    if {p.name for p in root.iterdir()} != {
        "global",
        "snapshot.json",
    } or not note.is_file():
        raise ValueError("incomplete runtime snapshot")
    expected = json.loads(note.read_bytes())
    if not isinstance(expected, dict) or expected.get("context") != context:
        raise ValueError("runtime snapshot context changed")
    if expected != manifest(root / "global", context):
        raise ValueError("runtime snapshot content changed")
    return expected


def snapshot(temp, zig, hit, publish):
    """A restored tree is immutable until verified. Never save project builds."""
    root = temp / "yavo-zig-runtime-v1"
    directory = root / "global"
    context = identity(zig)
    if hit:
        return "restored", directory, validate(root, context)
    if not publish:
        return "cold", Path(tempfile.mkdtemp(dir=temp)), None
    # mkdir also rejects partially restored entries, prefix matches and stale paths.
    root.mkdir()
    directory.mkdir()
    warm(
        zig,
        FLAGS,
        dict(seed.rust_free_environment()[0], ZIG_GLOBAL_CACHE_DIR=str(directory)),
    )
    info = manifest(directory, context)
    (root / "snapshot.json").write_text(
        json.dumps(info, sort_keys=True), encoding="utf-8"
    )
    return "primed", directory, info


def ci():
    temp = Path(os.environ["RUNNER_TEMP"]).resolve()
    explicit = os.environ.get("ZIG_GLOBAL_CACHE_DIR")
    if explicit:
        state, directory, info = "explicit", explicit, None
    else:
        zig = toolchain()
        try:
            state, directory, info = snapshot(
                temp,
                zig,
                os.getenv("YAVO_ZIG_HIT") == "true",
                os.getenv("YAVO_ZIG_PUBLISH") == "true",
            )
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            # Cache availability must not replace or suppress the actual build.
            print("Zig runtime snapshot unavailable, using a fresh directory:", error)
            state, directory, info = "fallback", Path(tempfile.mkdtemp(dir=temp)), None
    outputs = {
        "state": state,
        "directory": str(directory),
        "digest": info["sha256"] if info else "",
    }
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        for key, value in outputs.items():
            if "\n" in value or "\r" in value:
                raise ValueError("invalid output value")
            print(f"{key}={value}", file=out)
    print(json.dumps({"state": state, "snapshot": info}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["both", *FLAGS], default="both")
    parser.add_argument("--ci", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--ci-key", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.ci_key:
        digest = native_digest(toolchain())
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print(f"native={digest}", file=out)
        return
    if args.ci:
        ci()
        return
    zig = toolchain()
    modes = list(FLAGS) if args.mode == "both" else [args.mode]
    warm(zig, modes, seed.rust_free_environment()[0])
    print(
        json.dumps(
            {
                "host": seed.host_key(),
                "warmed": modes,
                "global_cache": os.environ.get("ZIG_GLOBAL_CACHE_DIR") or "Zig default",
            }
        )
    )


if __name__ == "__main__":
    try:
        main()
    except (seed.SeedError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))

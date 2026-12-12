"""Linux-only, isolated CI measurements for the first source-free baseline."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("assertions required")
root = Path.cwd().resolve()
sys.path[:0] = [str(root / "tools/ci"), str(root / "tools/seed")]
import perf_support as perf  # noqa: E402
import seed  # noqa: E402

base = root / "build/perf106"
out = base / "run"
src = out / "src"
suite = root / "benchmarks/small-c-v1"
rev = "44c43345dba116c72163d6180f8b564fe9d234ce"


def read(path):
    return json.loads(path.read_bytes())


save = perf.save
sha = perf.digest


def git(*args):
    return subprocess.check_output(["git", *args], cwd=root)


def identity(f):
    return dict(bytes=f.stat().st_size, sha256=sha(f))


def checked(*args, **opts):
    r = subprocess.run(
        list(map(str, args)),
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **opts,
    )
    if r.stderr:
        raise RuntimeError(r.stderr[:500])
    return r.stdout


seed_c = root / "selfhost/seed/yavo-selfhost.c"
runtime = root / "compiler/runtime/yavo_rt.h"
s0 = out / "s0"
cc = out / "yavo"
meter_path = out / "wait4"
version = seed.parse_lock((root / "compiler/toolchain.lock").read_text())[0]
zig = seed.zig_location(seed.yavo_home(), version)
env = {
    k: v
    for k, v in seed.rust_free_environment()[0].items()
    if not k.startswith(("YAVO_", "ZIG_"))
}
env.update(
    LC_ALL="C",
    YAVO_HOME=str(seed.yavo_home()),
    YAVO_NO_CACHE="1",
    TMPDIR=str(out / "tmp"),
)


def lane(kind):
    return {
        **env,
        "ZIG_GLOBAL_CACHE_DIR": str(out / "zig" / kind / "global"),
        "ZIG_LOCAL_CACHE_DIR": str(out / "zig" / kind / "local"),
    }


def record(name, argv, cwd=root, environment=None, spec=None, trace=None):
    directory = out / "records" / name
    if directory.exists():
        raise RuntimeError("existing sample " + name)
    m = perf.Meter(meter_path, directory)
    r = m.run(
        name,
        argv,
        cwd,
        environment or lane("selfhost"),
        timeout=240 if name == "bootstrap-seed" else 95,
    )
    assert (
        r["valid_isolation"]
        and r["host_after"]["allowed_cpu_affinity"]
        == read(out / "host.json")["snapshot"]["allowed_cpu_affinity"]
    )
    a, b = (x["cpu_ticks"]["cpu"] for x in (r["host_before"], r["host_after"]))
    delta = [e - s for s, e in zip(a, b)]
    busy = sum(delta[i] for i in (0, 1, 2, 5, 6)) / os.sysconf("SC_CLK_TCK")

    def cpu(u):
        return u["user_seconds"] + u["system_seconds"]

    r["outside_cpu_estimate_seconds"] = round(
        busy
        - cpu(r["rusage"])
        - r["observer_user_cpu_seconds"]
        - r["observer_system_cpu_seconds"]
        - cpu(r["supervisor_after"])
        + cpu(r["supervisor_before"]),
        6,
    )
    r["steal_ticks"] = delta[7]
    r["spec"] = spec or {}
    r["outside_cpu_warning"] = r["elapsed_seconds"] > 1 and r[
        "outside_cpu_estimate_seconds"
    ] > max(0.15, 0.10 * r["elapsed_seconds"])
    assert not Path(r["stdout"]["path"]).read_bytes()
    err = Path(r["stderr"]["path"]).read_bytes()
    if trace:
        match = re.fullmatch(rb"yavo: build cache (hit|miss) ([0-9a-f]{64})\n", err)
        assert match and match[1].decode() == trace, (name, err[:300])
        r["trace"] = err.decode().strip()
    else:
        assert not err, (name, err[:300])
    return r


def finish(r, **updates):
    r.update(updates)
    save(out / "samples" / (r["label"] + ".json"), r)
    print(
        r["label"],
        round(1000 * r["elapsed_seconds"], 3),
        "ms",
        r["rusage"]["maxrss_kib"],
        "KiB",
        flush=True,
    )


def original():
    perf.require_runner()
    assert git("rev-parse", "HEAD").decode().strip() == os.environ["GITHUB_SHA"]
    delta = git("diff", "--name-only", rev, "HEAD").decode().splitlines()
    assert all(
        k.startswith("benchmarks/small-c-v1/perf106/")
        or k == ".github/workflows/perf106.yml"
        for k in delta
    )
    assert not git("status", "--porcelain", "--untracked-files=no")
    assert seed.verify_record(seed.load_record(), seed.compiler_parts())["current"]
    assert not perf.foreign_builds(perf.proc_table())
    assert (
        checked(zig, "version", env={k: v for k, v in env.items() if k != "TMPDIR"})
        .strip()
        .decode()
        == version
    )
    assert not any(
        shutil.which(n, path=env["PATH"]) for n in ("rustc", "cargo", "rustup")
    )


def prepare():
    original()
    assert os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
    out.mkdir(parents=True)
    (out / "tmp").mkdir()
    seed.assemble(seed.compiler_parts(), src)
    host = perf.host_record()
    host["uname"][1] = "[host omitted]"
    save(out / "host.json", host)
    inputs = [
        seed_c,
        runtime,
        root / "compiler/toolchain.lock",
        root / "selfhost/seed/SEED.json",
        root / "tools/ci/perf_support.py",
        root / "tools/ci/perf_wait4.c",
        root / "tools/seed/seed.py",
        root / "selfhost/bootstrap.py",
        suite / "manifest.json",
        suite / "results/batch52-runtime.json",
        *sorted(suite.glob("*.yv")),
        *[root / "selfhost" / n for n in seed.compiler_parts()],
    ]
    save(out / "inputs.json", {str(p.relative_to(root)): identity(p) for p in inputs})
    save(out / "zig.json", {"identity": identity(zig), "version": version})
    checked(
        zig,
        "cc",
        "-O2",
        root / "tools/ci/perf_wait4.c",
        "-o",
        meter_path,
        env=lane("selfhost"),
    )
    for j, argv in enumerate(
        [
            ["/bin/true"],
            ["/bin/true"],
            [
                sys.executable,
                "-c",
                "v=bytearray(32*1024*1024);v[::4096]=b'x'*len(v[::4096])",
            ],
        ]
    ):
        buf = bytearray(64 * 1024 * 1024 if j == 1 else 0)
        r = record("control-" + str(j), argv)
        assert (
            r["rusage"]["maxrss_kib"] < 16 * 1024
            if j < 2
            else r["rusage"]["maxrss_kib"] > 30 * 1024
        )
        finish(r, parent_padding_bytes=len(buf))
    r = record(
        "bootstrap-seed",
        [zig, "cc", *seed.CC_FLAGS, "-I", runtime.parent, seed_c, "-o", s0],
    )
    finish(r, binary=identity(s0))


def backend(i):
    # Recompile the exact fixed point, forcing each translation unit to be new.
    compiler = s0 if i == 0 else cc
    generated = out / f"gen-{i}.c"
    r = record(f"frontend-{i}", [compiler, "emit-c", "main.yv", "-o", generated], src)
    assert generated.read_bytes() == seed_c.read_bytes()
    finish(r, generated=identity(generated))
    if i >= 8:
        return
    source = out / "input.c"
    source.write_bytes(
        generated.read_bytes() + f"\n/* perf106 uncached TU {i} */\n".encode()
    )
    target = cc if i == 0 else out / "rebuild"
    target.unlink(missing_ok=True)
    r = record(
        f"backend-{i}",
        [zig, "cc", *seed.CC_FLAGS, "-I", runtime.parent, source, "-o", target],
    )
    assert identity(target) == identity(s0)
    finish(r, binary=identity(target), translation_unit=identity(source))

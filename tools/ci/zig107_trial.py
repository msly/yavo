"""Native consumer of a cache produced by a different GitHub-hosted job."""

import re
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if not __debug__:
    raise RuntimeError("assertions are required")

root = Path.cwd()
sys.path.insert(0, str(root / "tools/seed"))
import seed
import warm_zig

temp = Path(os.environ["RUNNER_TEMP"])
work = Path(tempfile.mkdtemp(dir=temp, prefix="zt-"))
output = root / "build/zig107"
output.mkdir(parents=True, exist_ok=True)
state = os.environ["TRIAL_STATE"]
cache = Path(os.environ["TRIAL_DIR"])
zig = warm_zig.toolchain()
ctx = warm_zig.identity(zig)
producer = os.environ["TRIAL_PRODUCER"] == "true"
data = {
    "job": os.environ["GITHUB_JOB"],
    "run_id": os.environ["GITHUB_RUN_ID"],
    "sha": os.environ["GITHUB_SHA"],
    "platform": platform.platform(),
    "cpu": platform.processor(),
    "state": state,
    "ctx": ctx,
    "id": os.environ["TRIAL_DIGEST"],
    "producer": producer,
    "rows": [],
}


def dump():
    (output / "report.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


desc = subprocess.check_output([zig, "targets"]).decode()
native = desc.rsplit(".native = ", 1)[-1]
data["native"] = dict(re.findall(r'\.(triple|name|arch) = "([^"]+)"', native))
dump()
assert state in ("primed", "restored")
info = warm_zig.validate(cache.parent, ctx)
data["inventory"] = info
assert info["sha256"] == data["id"]
assert cache == temp / "yavo-zig-runtime-v1" / "global"
dump()
if producer or state == "primed":
    data["result"] = "producer" if producer else "cold-new-native"
    dump()
    sys.exit(0)
assert os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
env = seed.rust_free_environment()[0]
env = {k: v for k, v in env.items() if not k.startswith(("YAVO_", "ZIG_"))}
env.update(YAVO_HOME=str(seed.yavo_home()), YAVO_NO_CACHE="1", YAVO_ALLOC_CHECK="1")


def checked(command, env, cwd=work):
    t = time.perf_counter_ns()
    p = subprocess.run(
        list(map(str, command)),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        cwd=cwd,
        timeout=600,
    )
    elapsed = (time.perf_counter_ns() - t) / 1e6
    if p.returncode or p.stderr:
        raise RuntimeError((command, p.returncode, p.stderr[:1024]))
    return p.stdout, elapsed


setup = dict(
    env,
    ZIG_GLOBAL_CACHE_DIR=str(work / "setup"),
    ZIG_LOCAL_CACHE_DIR=str(work / "setup-local"),
)
compiler = work / ("yavo" + seed.EXE)
checked(
    [
        zig,
        "cc",
        *seed.CC_FLAGS,
        "-I",
        seed.RUNTIME_HEADER.parent,
        seed.SEED_C,
        "-o",
        compiler,
    ],
    setup,
)
seed.assemble(seed.compiler_parts(), work / "src")
checked([compiler, "emit-c", "main.yv", "-o", work / "self.c"], setup, work / "src")
assert (work / "self.c").read_bytes() == seed.SEED_C.read_bytes()
data["seed"] = seed.sha256_file(seed.SEED_C)
data["compiler"] = seed.sha256_file(compiler)
suite = root / "benchmarks/small-c-v1"
ref = next(
    c
    for c in json.loads((suite / "results/batch52-runtime.json").read_bytes())[
        "results"
    ]
    if c["id"] == "vec_transform"
)
assert ref["all_outputs_match"]
src = work / "bench.yv"
exe = work / ("bench" + seed.EXE)
cases = ref["small_correctness"] + [ref]
original = (suite / "vec_transform.yv").read_bytes()


def load():
    return list(os.getloadavg()) if hasattr(os, "getloadavg") else None


for i in range(3):
    src.write_bytes(b"// changed\n" * (i + 1) + original)
    pair = {}
    for arm in ["restored", "empty"] if i % 2 == 0 else ["empty", "restored"]:
        test = work / f"{i}-{arm}"
        test.mkdir()
        g = test / "g"
        if arm == "restored":
            shutil.copytree(cache, g)
            assert warm_zig.manifest(g, ctx) == info
        else:
            assert not g.exists()
        trial = dict(
            env, ZIG_GLOBAL_CACHE_DIR=str(g), ZIG_LOCAL_CACHE_DIR=str(test / "l")
        )
        assert not (test / "l").exists()
        for mode in ["release", "debug"]:
            exe.unlink(missing_ok=True)
            generated = work / "bench.c"
            generated.unlink(missing_ok=True)
            args = [compiler, "build", src, "-o", exe, "--emit-c", generated]
            if mode == "release":
                args.append("--release")
            before = load()
            out, ms = checked(args, trial)
            after = load()
            assert not out
            checks = []
            for case in cases:
                raw, _ = checked([exe, *case["args"]], trial)
                assert (
                    raw.replace(b"\r\n", b"\n") == case["expected_stdout"].encode()
                ), raw
                checks.append(raw.decode())
            row = {
                "round": i,
                "arm": arm,
                "mode": mode,
                "wall_ms": ms,
                "before": before,
                "after": after,
                "source": seed.sha256_file(src),
                "generated": seed.sha256_file(generated),
                "exe": seed.sha256_file(exe),
                "bytes": exe.stat().st_size,
                "outputs": checks,
                "argv": list(map(str, args)),
                "global": str(g),
                "local": str(test / "l"),
            }
            data["rows"].append(row)
            print(i, arm, mode, ms, flush=True)
            dump()
            if mode in pair:
                assert row["generated"] == pair[mode]["generated"]
                if mode == "release":
                    assert row["exe"] == pair[mode]["exe"]
            pair[mode] = row
        shutil.rmtree(test)
assert len({x["generated"] for x in data["rows"]}) == 3
assert warm_zig.validate(cache.parent, ctx) == info
# Mutate only this disposable download. No save step ever follows.
sample = next(x for x in cache.rglob("*") if x.is_file() and x.stat().st_size > 0)
with sample.open("r+b") as f:
    b = f.read(1)
    f.seek(0)
    f.write(bytes([b[0] ^ 1]))
target = work / "outputs.txt"
os.environ.update(
    GITHUB_OUTPUT=str(target), YAVO_ZIG_HIT="true", YAVO_ZIG_PUBLISH="false"
)
warm_zig.ci()
fallback = dict(line.split("=", 1) for line in target.read_text().splitlines())
assert fallback["state"] == "fallback" and not fallback["digest"]
fresh = Path(fallback["directory"])
assert fresh != cache and not list(fresh.iterdir())
exe.unlink()
trial = dict(
    env, ZIG_GLOBAL_CACHE_DIR=str(fresh), ZIG_LOCAL_CACHE_DIR=str(work / "recovery")
)
checked([compiler, "build", src, "-o", exe, "--release"], trial)
assert seed.sha256_file(exe) == pair["release"]["exe"]
for case in cases:
    assert (
        checked([exe, *case["args"]], trial)[0].replace(b"\r\n", b"\n")
        == case["expected_stdout"].encode()
    )
data["corruption"] = {
    "state": "fallback",
    "outputs_checked": len(cases),
    "binary": seed.sha256_file(exe),
}
data["result"] = "passed"
dump()

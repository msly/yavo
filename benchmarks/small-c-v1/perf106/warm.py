"""Isolate global Zig toolchain reuse; no Yavo memo or reused program outputs."""

import shutil

from core import (
    checked,
    env,
    finish,
    identity,
    lane,
    original,
    os,
    out,
    prepare,
    read,
    record,
    rev,
    root,
    s0,
    save,
    seed_c,
    sha,
    src,
    zig,
)
from measure import cases, native, verify, write_case


def inventory(path):
    all_files = [p for p in path.rglob("*") if p.is_file()]
    return {
        "count": len(all_files),
        "bytes": sum(x.stat().st_size for x in all_files),
        "largest": [
            {"file": str(p.relative_to(path)), **identity(p)}
            for p in sorted(all_files, key=lambda p: -p.stat().st_size)[:8]
        ],
    }


def main():
    prepare()
    self_c = out / "seed-self.c"
    assert not checked(s0, "emit-c", "main.yv", "-o", self_c, cwd=src, env=env)
    assert identity(self_c) == identity(seed_c)
    # A separate global cache and a distinct working directory for the tiny C producer.
    producer = out / "unrelated"
    producer.mkdir()
    empty = producer / "empty.c"
    empty.write_text("int main(void){return 0;}\n")
    all_runs = []
    for index in range(3):
        for mode in ["debug", "release"] if index % 2 == 0 else ["release", "debug"]:
            stamp = f"{mode}-{index}"
            case = cases[1]
            project = out / "application" / stamp
            source = write_case(case, project, index + 1)
            target = project / "program"
            cmd = native(source, target, mode, s0)
            order = (
                ["cold", "primed"]
                if (index + int(mode == "release")) % 2 == 0
                else ["primed", "cold"]
            )
            pair = []
            for arm in order:
                key = f"{stamp}-{arm}"
                global_root = out / "zig" / key / "global"
                assert not global_root.exists()
                app_env = lane(key)
                if arm == "primed":
                    pre_env = lane(key + "-producer")
                    pre_env["ZIG_GLOBAL_CACHE_DIR"] = app_env["ZIG_GLOBAL_CACHE_DIR"]
                    assert (
                        pre_env["ZIG_LOCAL_CACHE_DIR"] != app_env["ZIG_LOCAL_CACHE_DIR"]
                    )
                    flags = ["-O2", "-s"] if mode == "release" else ["-O0", "-g"]
                    pre_cmd = [
                        zig,
                        "cc",
                        "-std=c17",
                        "-fno-strict-aliasing",
                        *flags,
                        empty,
                        "-o",
                        producer / "empty",
                    ]
                    pre = record(stamp + "-prime", pre_cmd, producer, pre_env)
                    assert checked(producer / "empty", cwd=producer, env=pre_env) == b""
                    finish(pre, cache=inventory(global_root), source=identity(empty))
                assert not (out / "zig" / key / "local").exists()
                target.unlink(missing_ok=True)
                row = record(
                    key,
                    cmd,
                    project,
                    app_env,
                    spec={"source": identity(source), "order": order},
                )
                pair.append(sha(target))
                finish(
                    row,
                    cache=inventory(global_root),
                    binary=identity(target),
                    verified=verify(target, case, True),
                )
                all_runs.append(key)
                shutil.rmtree(out / "zig" / key)
            if mode == "release":
                assert len(set(pair)) == 1
    original()
    assert len(all_runs) == 12
    for f, v in read(out / "inputs.json").items():
        assert identity(root / f) == v
    save(
        out / "done.json",
        dict(
            status="passed",
            job="warm",
            records=len(list((out / "samples").glob("*.json"))),
            commit=os.environ["GITHUB_SHA"],
            run_id=os.environ["GITHUB_RUN_ID"],
            source=rev,
            raw={f.name: identity(f) for f in (out / "samples").glob("*.json")},
        ),
    )


if __name__ == "__main__":
    main()

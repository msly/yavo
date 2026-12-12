"""Measure native Yavo builds. Independent invocations never overlap within a job."""

from core import (
    backend,
    cc,
    checked,
    env,
    finish,
    identity,
    lane,
    original,
    os,
    out,
    perf,
    prepare,
    read,
    record,
    rev,
    root,
    runtime,
    save,
    seed,
    seed_c,
    sha,
    shutil,
    src,
    subprocess,
    suite,
    sys,
    zig,
)

manifest = read(suite / "manifest.json")
cases = manifest["cases"]
reference = {
    a["id"]: a for a in read(suite / "results/batch52-runtime.json")["results"]
}
assert len(cases) == 4 and manifest["samples"] == 7


def verify(exe, case, big=False):
    ref = reference[case["id"]]
    rows = ref["small_correctness"]
    assert ref["all_outputs_match"] and [s["args"] for s in rows] == case["small_args"]
    rows = rows + ([ref] if big else [])
    for row in rows:
        assert checked(exe, *row["args"], env=env) == row["expected_stdout"].encode()
    return len(rows)


def write_case(case, d, i):
    d.mkdir(exist_ok=True, parents=True)
    f = d / (case["id"] + ".yv")
    data = (suite / f.name).read_bytes()
    f.write_bytes((b"// warmup\n" if i == 0 else b"// touched\n" * (i + 1)) + data)
    return f


def native(source, target, mode, compiler=cc, emit=None):
    return (
        [compiler, "build", source, "-o", target]
        + (["--release"] if mode == "release" else [])
        + (["--emit-c", emit] if emit else [])
    )


def generated(source, dest):
    dest.unlink(missing_ok=True)
    assert not checked(cc, "emit-c", source, "-o", dest, env=env)
    return identity(dest)


def build_matrix():
    # Fresh per-build Zig roots and warmed per-workload roots. Yavo memo disabled.
    for n, case in enumerate(cases):
        name = case["id"]
        d = out / "matrix" / name
        seen = set()
        for i in range(8):
            source = write_case(case, d, i)
            emit = generated(source, d / "expected.c")
            assert emit["sha256"] not in seen
            seen.add(emit["sha256"])
            modes = ["debug", "release"] if (i + n) % 2 == 0 else ["release", "debug"]
            for mode in modes:
                paths = ["warm", "cold"] if i else ["warm"]
                if (i + n) % 2:
                    paths.reverse()
                releases = set()
                for cache in paths:
                    label = f"{name}-{mode}-{cache}-{i}"
                    key = label if cache == "cold" else f"{name}-{mode}"
                    z = out / "zig" / key
                    if cache == "cold" or not i:
                        assert not z.exists()
                    else:
                        assert z.is_dir()
                    target = d / "program"
                    target.unlink(missing_ok=True)
                    cmd = native(source, target, mode)
                    spec = dict(
                        case=name,
                        mode=mode,
                        cache=cache,
                        round=i,
                        source=identity(source),
                        generated=emit,
                    )
                    r = record(label, cmd, environment=lane(key), spec=spec)
                    finish(
                        r,
                        binary=identity(target),
                        verified=verify(target, case, i == 7),
                    )
                    if mode == "release":
                        releases.add(sha(target))
                    if cache == "cold":
                        shutil.rmtree(z)
                if mode == "release":
                    assert len(releases) == 1
        # Opt-in memo: a miss followed by seven hits on the exact same output.
        for mode in ["debug", "release"]:
            memo = d / ("memo-" + mode)
            memo.mkdir()
            env2 = {
                **lane(f"{name}-{mode}"),
                "YAVO_NO_CACHE": "0",
                "YAVO_CACHE_DIR": str(memo),
                "YAVO_CACHE_TRACE": "1",
            }
            target = d / ("same-" + mode)
            for i in range(8):
                r = record(
                    f"{name}-{mode}-memo-{i}",
                    native(source, target, mode, emit=d / f"memo-{mode}-{i}.c"),
                    environment=env2,
                    trace="hit" if i else "miss",
                    spec=dict(
                        case=name,
                        mode=mode,
                        cache="memo",
                        round=i,
                        source=identity(source),
                        generated=emit,
                    ),
                )
                assert identity(d / f"memo-{mode}-{i}.c") == emit
                st = target.stat()
                state = [
                    st.st_dev,
                    st.st_ino,
                    st.st_size,
                    st.st_mtime_ns,
                    st.st_ctime_ns,
                    sha(target),
                    r["trace"].split()[-1],
                ]
                if i == 0:
                    initial = state
                assert state == initial
                finish(
                    r,
                    binary=identity(target),
                    verified=verify(target, case),
                    output_state=state,
                )


def make_probe():
    # Trusted anchors belong only to the pinned seed. No new mode in the production compiler.
    text = seed_c.read_text()

    def exactly(line, before="", after=""):
        nonlocal text
        pat = "\n" + line + "\n"
        assert text.count(pat) == 1, line
        text = text.replace(pat, "\n" + before + "\n" + line + "\n" + after + "\n")

    exactly(
        '#include "yavo_rt.h"',
        after="""
#include <time.h>
static long long perf106_ns[8];
static void perf106_mark(int i) {
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    perf106_ns[i]=(long long)t.tv_sec*1000000000LL+t.tv_nsec;
}
static void perf106_dump(void) {
    FILE *out=fopen(getenv("PERF106_PHASES"),"w");
    if (!out) abort();
    for(int i=0;i<8;++i) fprintf(out,"%lld\\n",perf106_ns[i]);
    if(fclose(out)) abort();
}""",
    )
    exactly(
        "sh_result_8 t_230 = sh_fn_4(t_226, t_227, t_228, t_229);",
        "perf106_mark(0);",
        "perf106_mark(1);",
    )
    exactly(
        "yv_string t_249 = sh_fn_398((v_1059).f_0, (v_1059).f_1, t_248);",
        "perf106_mark(2);",
        "perf106_mark(5);",
    )
    exactly("sh_fn_407(v_124886, v_124890, v_124925);", after="perf106_mark(3);")
    exactly("sh_fn_656(&(v_124925), v_124886, v_124890);", before="perf106_mark(4);")
    exactly(
        "int s_38085 = yv_process_run(t_38082, v_144064, t_38083, &t_38084.val, &c_38085, 13283, 28);",
        "perf106_mark(6);",
        "perf106_mark(7);",
    )
    exactly("return yv_rt_exit();", before="perf106_dump();")
    return text


def profile():
    probe = out / "profile-compiler"
    instrumented = out / "instrumented.c"
    instrumented.write_text(make_probe())
    r = record(
        "build-probe",
        [zig, "cc", *seed.CC_FLAGS, "-I", runtime.parent, instrumented, "-o", probe],
    )
    finish(r, binary=identity(probe), input=identity(instrumented))
    for case in [None] + cases:
        name = case["id"] if case else "selfhost"
        d = out / "probe" / name
        d.mkdir(parents=True)
        caseenv = lane("profile-" + name)
        for i in range(8):
            dest = d / "probe.c"
            dest.unlink(missing_ok=True)
            phase = d / f"{i}.ns"
            env2 = {**caseenv, "PERF106_PHASES": str(phase)}
            if case:
                source = write_case(case, d, i)
                expected = generated(source, d / "plain.c")
                target = d / "program"
                target.unlink(missing_ok=True)
                cmd = native(source, target, "release", probe, dest)
            else:
                expected = identity(seed_c)
                cmd = [probe, "emit-c", "main.yv", "-o", dest]
            r = record(
                f"profile-{name}-{i}",
                cmd,
                root if case else src,
                env2,
                spec=dict(case=name, round=i),
            )
            assert identity(dest) == expected
            ns = list(map(int, phase.read_text().splitlines()))
            assert len(ns) == 8 and (ns[-2:] == [0, 0] if not case else ns[7] > ns[6])
            active = ns if case else ns[:6]
            assert active[0] > 0 and active == sorted(active)
            phases = dict(
                load_parse=ns[1] - ns[0],
                registry=ns[3] - ns[2],
                checked_bodies=ns[4] - ns[3],
                finalize_c=ns[5] - ns[4],
                zig=ns[7] - ns[6],
            )
            assert all(x > 0 for x in list(phases.values())[:4])
            assert sum(phases.values()) < r["elapsed_seconds"] * 1e9
            finish(
                r,
                marks=ns,
                phases_ns=phases,
                generated=expected,
                verified=verify(target, case) if case else 0,
            )


def pch_pairs():
    # This is a backend-only experiment, using exactly the production Release flags.
    d = out / "pairs"
    d.mkdir()
    header = d / "yavo_rt.h"
    shutil.copyfile(runtime, header)
    pch = d / "yavo_rt.pch"
    c = d / "main.c"
    flags = [zig, "cc", "-std=c17", "-fno-strict-aliasing", "-O2", "-s", "-I", d]
    zenv = lane("pairs")
    # Warm the pinned toolchain before timing header creation.
    c.write_text("int main(void){return 0;}\n")
    finish(record("pair-preheat", [*flags, c, "-o", d / "preheat"], environment=zenv))
    r = record(
        "create-pch", [*flags, "-x", "c-header", header, "-o", pch], environment=zenv
    )
    binding = identity(pch)
    finish(r, pch=binding)
    for n, case in enumerate(cases):
        name = case["id"]
        seen = set()
        for i in range(8):
            source = write_case(case, d / name, i)
            generated_id = generated(source, c)
            assert generated_id["sha256"] not in seen
            seen.add(generated_id["sha256"])
            order = ["plain", "pch"] if (i + n) % 2 == 0 else ["pch", "plain"]
            results = set()
            for kind in order:
                target = d / kind
                target.unlink(missing_ok=True)
                args = (
                    flags
                    + (["-include-pch", pch] if kind == "pch" else [])
                    + [c, "-o", target]
                )
                r = record(
                    f"pair-{name}-{kind}-{i}",
                    args,
                    environment=zenv,
                    spec=dict(
                        round=i,
                        case=name,
                        arm=kind,
                        order=order,
                        generated=generated_id,
                    ),
                )
                assert identity(pch) == binding
                results.add(sha(target))
                finish(r, binary=identity(target), verified=verify(target, case))
            assert len(results) == 1
    # A missing PCH must fail, otherwise an ignored flag could masquerade as a hit.
    negative = subprocess.run(
        [*flags, "-include-pch", d / "absent.pch", c, "-o", d / "negative"],
        env=zenv,
        capture_output=True,
    )
    assert (
        negative.returncode != 0
        and b"absent.pch" in negative.stderr
        and not (d / "negative").exists()
    )
    save(
        out / "negative.json",
        {"exit_code": negative.returncode, "stderr": negative.stderr.decode()[:800]},
    )


def main():
    job = sys.argv[1]
    assert job in ("compiler", "programs")
    prepare()
    backend(0)
    if job == "compiler":
        for i in range(1, 10):
            backend(i)
        profile()
    else:
        # Establish C and binary fixed points on this runner as well.
        backend(1)
        build_matrix()
        pch_pairs()
    original()
    for f, v in read(out / "inputs.json").items():
        assert identity(root / f) == v
    rows = [read(p) for p in sorted((out / "samples").glob("*.json"))]
    assert all(
        r["valid_isolation"] and r["exit_code"] == 0 and r["supervisor_exit_code"] == 0
        for r in rows
    )
    assert len(rows) == (
        3 + 1 + 10 + 8 + 1 + 40
        if job == "compiler"
        else 3 + 1 + 4 + 4 * 2 * (15 + 8) + 2 + 4 * 8 * 2
    ), len(rows)
    save(
        out / "done.json",
        dict(
            status="passed",
            job=job,
            records=len(rows),
            commit=os.environ["GITHUB_SHA"],
            run_id=os.environ["GITHUB_RUN_ID"],
            source=rev,
            raw={f.name: identity(f) for f in (out / "samples").glob("*.json")},
            final_host=perf.snapshot(),
        ),
    )


if __name__ == "__main__":
    main()

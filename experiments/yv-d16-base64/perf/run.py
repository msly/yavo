"""Linux-only D16 Release replay. No shell or external codec on the measured path."""
import argparse
from contextlib import ExitStack
import fcntl
import itertools
import json
import os
from pathlib import Path
import platform
import resource
from statistics import median
import subprocess as sp
import sys
import tempfile

from fixtures import GOLDEN, MiB, MODES, SIZES, data, require

HERE = Path(__file__).resolve().parent
CI = HERE.parents[2] / "tools/ci"
sys.path.insert(0, str(CI))
from perf_support import digest, foreign_builds, proc_table

LOCK = "68c80a89b27a80a76cd43bc5d70e7bd127d5faa55c2d56e3f3ec42978c010caa"
SOURCE = CI / "perf_wait4.c"
ARMS = ("encode", "decode", "pipe")
ORDER = list(itertools.permutations(ARMS))
CAT = Path("/usr/bin/cat")
LIMIT = 16 * MiB


def quiet(work, reserve=0):
    stat = os.statvfs(work)
    require(stat.f_bavail * stat.f_frsize >= 3_000_000_000 + reserve, "3 GB reserve")
    require(stat.f_favail >= 150_032, "inode reserve")
    require(not foreign_builds(proc_table()), "concurrent build")


def materialize(path, mib, mode, want):
    with path.open("xb") as stream:
        for chunk in data(mib, mode):
            stream.write(chunk)
    path.chmod(0o400)
    verify(path, want)


def verify(path, want):
    require(path.stat().st_size == want["bytes"] and digest(path) == want["sha256"],
            f"{path.name}: output differs from frozen oracle")


def meter(work):
    # Extend only a private copy: accept a pipe at either end and expose its
    # monotonic start for the common wall span of overlapping processes.
    source = SOURCE.read_text()
    edits = (
        ('open("/dev/null", O_RDONLY)', 'dup(STDIN_FILENO)'),
        ('open(argv[2],', "argv[2][0] == '-' ? dup(STDOUT_FILENO) : open(argv[2],"),
        ('(void)setpgid(child, child);', 'close(0); close(1); (void)setpgid(child, child);'),
        ('usage_json(f, &child_usage);',
         r'usage_json(f, &child_usage); fprintf(f, ",\"start\":%.9f", started);'),
    )
    for before, after in edits:
        require(source.count(before) == 1, "wait4 meter source changed")
        source = source.replace(before, after)
    (work / "meter.c").write_text(source)
    sp.run(["cc", "-O2", "-std=c17", "meter.c", "-o", "meter"],
           cwd=work, env={**os.environ, "TMPDIR": str(work)}, check=True)


def usage(work, phase):
    raw = json.loads((work / phase).read_bytes())
    err = (work / (phase + ".err")).read_bytes()
    require(not raw["timed_out"] and raw["exit_code"] == 0 and not err, f"{phase}: {err[:200]!r}")
    u = raw["rusage"]
    return dict(start=raw["start"], seconds=raw["elapsed_seconds"], rss_kib=u["maxrss_kib"],
                user_s=u["user_seconds"], sys_s=u["system_seconds"],
                major_faults=u["major_faults"], involuntary_switches=u["involuntary_context_switches"])


def trial(args, work, mode, arm, want, limit=False):
    quiet(work, 96 * MiB)
    affinity = os.sched_getaffinity(0)
    stats = {}

    def launch(stack, phase, source, stdin, cpu, to_pipe):
        os.sched_setaffinity(0, {cpu})
        cap = ["/usr/bin/prlimit", f"--as={LIMIT}", "--"] if limit else []
        command = [work / "meter", phase, "-" if to_pipe else "out", phase + ".err", "120", "--",
                   *cap, args.release, phase, *MODES[mode], source]
        try:
            return stack.enter_context(sp.Popen(command, cwd=work, stdin=stdin,
                                       stdout=sp.PIPE if to_pipe else sp.DEVNULL))
        finally:
            os.sched_setaffinity(0, affinity)

    with ExitStack() as stack:
        if arm == "pipe":
            os.sched_setaffinity(0, affinity - {args.cpu, args.helper} or affinity)
            try:
                cat = stack.enter_context(sp.Popen([CAT, "input.bin"], cwd=work,
                                                   stdin=sp.DEVNULL, stdout=sp.PIPE))
            finally:
                os.sched_setaffinity(0, affinity)
            enc = launch(stack, "encode", "-", cat.stdout, args.cpu, True)
            cat.stdout.close()
            stats["pipe_capacity"] = fcntl.fcntl(enc.stdout, fcntl.F_GETPIPE_SZ)
            dec = launch(stack, "decode", "-", enc.stdout, args.helper, False)
            enc.stdout.close()
            codes = [p.wait(timeout=130) for p in (dec, enc, cat)]
            phases = ("encode", "decode")
        else:
            source = "input.bin" if arm == "encode" else "input.b64"
            child = launch(stack, arm, source, sp.DEVNULL, args.cpu, False)
            codes = [child.wait(timeout=130)]
            phases = (arm,)
        if any(codes):
            errors = [(work / (stage + ".err")).read_bytes()[:200] for stage in phases]
            raise RuntimeError(f"{mode} {arm}: exit codes {codes}, errors {errors}")
    quiet(work)
    records = {phase: usage(work, phase) for phase in phases}
    start = min(item["start"] for item in records.values())
    end = max(item["start"] + item["seconds"] for item in records.values())
    verify(work / "out", want[mode if arm == "encode" else "binary"])
    stats.update(ms=round((end - start) * 1000, 6), process=records)
    if limit:
        stats["rlimit_as"] = LIMIT
    if args.journal:
        record = dict(variant=mode, arm=arm, bytes=want["binary"]["bytes"], result=stats)
        print(json.dumps(record), file=args.journal, flush=True)
    return stats


def spread(values):
    mid = median(values)
    return dict(p50=round(mid, 6), mad=round(median(abs(x-mid) for x in values), 6),
                low=min(values), high=max(values))


def summarize(samples, mib, input_bytes):
    wall = spread([row["ms"] for row in samples])
    return dict(wall_ms=wall, binary_mib_s=round(mib * 1000 / wall["p50"], 3),
                input_mib_s=round(input_bytes / MiB * 1000 / wall["p50"], 3),
                rss_kib={stage: spread([row["process"][stage]["rss_kib"] for row in samples])
                         for stage in samples[0]["process"]})


def run(args, work):
    require(digest(GOLDEN) == LOCK, "golden manifest changed")
    expected = json.loads(GOLDEN.read_bytes())
    quiet(work, 256 * MiB)
    meter(work)
    machine = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                   if line.startswith("model name"))
    result = dict(schema="yv-d16-base64/1", kernel=platform.release(), machine=platform.machine(),
                  cpu_label=machine, cpu=args.cpu, decoder_cpu=args.helper, python=platform.python_version(),
                  sha256={k: digest(v) for k, v in dict(release=args.release, cat=CAT, runner=Path(__file__),
                          fixtures=HERE / "fixtures.py", golden=GOLDEN, wait4=SOURCE,
                          meter_c=work / "meter.c", meter=work / "meter").items()},
                  affinity=sorted(os.sched_getaffinity(0)), oracle=expected, warmups=1,
                  retained=len(ORDER), order=ORDER, cases={})
    if args.emission:
        result["sha256"]["emission"] = digest(args.emission)
    if args.journal:
        print(json.dumps(result), file=args.journal, flush=True)
    for mib in SIZES:
        quiet(work, 256 * MiB)
        want = expected[str(mib)]
        with tempfile.TemporaryDirectory(dir=work) as temp:
            case = Path(temp)
            os.link(work / "meter", case / "meter")
            materialize(case / "input.bin", mib, "binary", want["binary"])
            modes = result["cases"][str(mib)] = {}
            for mode in MODES:
                print(f"D16 {mib} MiB {mode}", file=sys.stderr, flush=True)
                encoded = case / "input.b64"
                materialize(encoded, mib, mode, want[mode])
                row = modes[mode] = dict(flags=MODES[mode], load_start=os.getloadavg(),
                                         arms={arm: {} for arm in ARMS})
                timed = mode in ("standard", "url_raw")
                if timed:
                    for i, order in enumerate([ARMS, *ORDER]):
                        for arm in order:
                            sample = trial(args, case, mode, arm, want)
                            if i:
                                row["arms"][arm].setdefault("samples", []).append(sample)
                for arm, val in row["arms"].items():
                    if timed:
                        input_size = want[mode if arm == "decode" else "binary"]["bytes"]
                        val["summary"] = summarize(val["samples"], mib, input_size)
                    if not timed or mib == 64:
                        val["control"] = trial(args, case, mode, arm, want, limit=mib == 64)
                row["load_end"] = os.getloadavg()
                verify(encoded, want[mode])
                verify(case / "input.bin", want["binary"])
                encoded.unlink()  # Private file generated above, never a user-supplied path.
    require(digest(args.release) == result["sha256"]["release"], "Release changed")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", required=True, type=Path)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--emission", type=Path)
    parser.add_argument("--journal", type=argparse.FileType("x"), help="optional fresh JSONL, includes warmups")
    parser.add_argument("--cpu", required=True, type=int)
    parser.add_argument("--helper", required=True, type=int)
    args = parser.parse_args()
    args.release = args.release.resolve(strict=True)
    require({args.cpu, args.helper} <= os.sched_getaffinity(0) and args.cpu != args.helper,
            "choose two distinct allowed CPUs")
    require(not os.getenv("LD_PRELOAD"), "remove external interposition")
    # Fail closed on runaway output, even if a candidate has a regression.
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    require(soft == resource.RLIM_INFINITY or soft >= 96 * MiB, "insufficient output file limit")
    resource.setrlimit(resource.RLIMIT_FSIZE, (96 * MiB, hard))
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(), prefix="yv-d16-") as work:
        print(json.dumps(run(args, Path(work)), indent=2))

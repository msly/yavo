"""YV-D17 Linux Release A/B: reuse the exact D16 oracle, process meter and CLI.

python3 -B experiments/yv-d17-base64/perf/paired.py --baseline "$OLD" \
  --candidate "$NEW" --cpu 7 --helper 6 --scratch "$SCRATCH" \
  --journal "$SCRATCH/pairs.jsonl" > "$SCRATCH/raw.json"

Size = original binary MiB, not encoded input. All trials check against D16
byte lengths and SHA-256; stderr, exit codes and concurrent builds are checked
by D16. Named-file stdout and the decoder's stdout use regular warm-cache
files, not /dev/null. The real pipe runs cat | encode - | decode -. Peak RSS
is Linux wait4 KiB per process; do not sum noncoincident pipeline peaks.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import resource
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
D16 = HERE.parents[1] / "yv-d16-base64" / "perf"
sys.path.insert(0, str(D16))
import run as d16
from fixtures import GOLDEN, MiB, MODES, SIZES, require
from perf_support import digest

# Pins predate candidate measurements. The D16 measurement file also identifies
# the original machine's binaries; a fresh build elsewhere need not match them.
REPLAY = D16 / "linux-x64.json"
PINS = {
    "d16_reference": (REPLAY, "96fd38a61eacabdb2d716e48f11e67c4d89e5707a29162ef32845adfa4d95631"),
    "d16_runner": (D16 / "run.py", "4fde7536cadf395c31e04449bc675cdb56e30ce06cb6bb4b477cbef45881830d"),
    "d16_fixtures": (D16 / "fixtures.py", "30a2c4b9f4ce9169f700efcacecae3f714879762f5d5952f9a27713d3873497f"),
    "golden": (GOLDEN, "68c80a89b27a80a76cd43bc5d70e7bd127d5faa55c2d56e3f3ec42978c010caa"),
    "meter_source": (d16.SOURCE, "2beeac075d84553e30c79d8c74d2cc8d87b289331ec6dc876bb5a89e6a45df83"),
    "support": (d16.CI / "perf_support.py", "bd566adbcbeea168857bda0497303933586e5f9be467e37bc846ebf6ccb71efd"),
}
N = 8
AB = ("baseline", "candidate")


def free(path):
    info = os.statvfs(path)
    return {"bytes": info.f_bavail * info.f_frsize, "inodes": info.f_favail}


def summarize(pairs, mib, input_bytes):
    retained = pairs[1:]  # One full warmup pair, never trim retained outliers.
    summary = {side: d16.summarize([r[side] for r in retained], mib, input_bytes)
               for side in AB}
    a, b = [summary[side]["wall_ms"]["p50"] for side in AB]
    deltas = [100 * (1 - r["candidate"]["ms"] / r["baseline"]["ms"]) for r in retained]
    summary.update(wall_reduction_pct=round(100 * (1 - b/a), 6),
                   paired_reduction_pct=d16.spread(deltas),
                   candidate_faster_pairs=sum(x > 0 for x in deltas))
    return summary


def run(args, work):
    for label, (path, lock) in PINS.items():
        require(digest(path) == lock, f"D16 lock changed: {label}")
    d16.quiet(work, 320 * MiB)
    d16.meter(work)
    binaries = {side: getattr(args, side).resolve(strict=True) for side in AB}
    expected = json.loads(GOLDEN.read_bytes())
    d16_reference = json.loads(REPLAY.read_bytes())
    require(expected == d16_reference["oracle"], "D16 truth changed")
    machine = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                   if line.startswith("model name"))
    hashes = {label: lock for label, (_, lock) in PINS.items()}
    hashes.update({k: digest(v) for k, v in dict(**binaries, runner=Path(__file__),
                   cat=d16.CAT, meter_c=work/"meter.c", meter=work/"meter").items()})
    report = dict(schema="yv-d17-base64/1", kernel=platform.release(), machine=platform.machine(),
                  cpu_label=machine, cpu=args.cpu, decoder_cpu=args.helper, python=platform.python_version(),
                  affinity=sorted(os.sched_getaffinity(0)), sha256=hashes,
                  original_binary=hashes["baseline"] == d16_reference["sha256"]["release"],
                  oracle=expected, warmup_pairs=1, retained_pairs=N, cases={}, min_free=free(work))
    if args.journal:
        print(json.dumps(report), file=args.journal, flush=True)
    cfg = SimpleNamespace(cpu=args.cpu, helper=args.helper, journal=None)
    for mib in SIZES:
        d16.quiet(work, 320 * MiB)
        want = expected[str(mib)]
        with tempfile.TemporaryDirectory(dir=work) as temp:
            case = Path(temp)
            os.link(work / "meter", case / "meter")
            d16.materialize(case/"input.bin", mib, "binary", want["binary"])
            modes = report["cases"][str(mib)] = {}
            for index, mode in enumerate(MODES):
                print(f"{mib} MiB {mode}", file=sys.stderr, flush=True)
                encoded = case/"input.b64"
                d16.materialize(encoded, mib, mode, want[mode])
                row = modes[mode] = dict(flags=MODES[mode], load_start=os.getloadavg(),
                                         arms={arm: {"pairs": []} for arm in d16.ARMS})
                for i in range(N + 1):
                    # Rotate arm order; within every cell, adjacent A/B then
                    # B/A, four of each. Pair 0 is the only excluded warmup.
                    order = d16.ORDER[(i + index) % len(d16.ORDER)]
                    for pos, arm in enumerate(order):
                        sides = AB if (i + index) % 2 else AB[::-1]
                        pair = dict(index=i, position=pos, order=sides)
                        for side in sides:
                            cfg.release = binaries[side]
                            pair[side] = d16.trial(cfg, case, mode, arm, want)
                            for key, value in free(work).items():
                                report["min_free"][key] = min(report["min_free"][key], value)
                        row["arms"][arm]["pairs"].append(pair)
                        if args.journal:
                            print(json.dumps(dict(mib=mib, mode=mode, arm=arm, **pair)),
                                  file=args.journal, flush=True)
                for arm, arm_data in row["arms"].items():
                    input_bytes = want[mode if arm == "decode" else "binary"]["bytes"]
                    arm_data["summary"] = summarize(arm_data["pairs"], mib, input_bytes)
                row["load_end"] = os.getloadavg()
                d16.verify(encoded, want[mode])
                d16.verify(case/"input.bin", want["binary"])
                encoded.unlink()  # Private input generated above, not a supplied path.
    for side, path in binaries.items():
        require(digest(path) == hashes[side], f"{side} binary changed")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("scratch", *AB):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--cpu", required=True, type=int)
    parser.add_argument("--helper", required=True, type=int)
    parser.add_argument("--journal", type=argparse.FileType("x"))
    args = parser.parse_args()
    require({args.cpu, args.helper} <= os.sched_getaffinity(0) and args.cpu != args.helper,
            "choose two distinct allowed CPUs")
    require(not os.getenv("LD_PRELOAD"), "remove external interposition")
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    require(soft == resource.RLIM_INFINITY or soft >= 96 * MiB, "insufficient output file limit")
    resource.setrlimit(resource.RLIMIT_FSIZE, (96 * MiB, hard))
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True), prefix="yv-d17-") as temp:
        print(json.dumps(run(args, Path(temp)), separators=(",", ":")))

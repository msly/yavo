"""Independent encode-only rerun. Never replace the primary 8-pair grid.

Use the same --baseline, --candidate, --cpu, --helper, --scratch as paired.py
and --grid raw.json. Repeat all >=5% median slowdowns and the URL-padded
1/8 MiB controls. Reverse the primary starting order in each cell.
At 64 MiB only, flush the prior trial's output by fdatasync OUTSIDE the
measured process span, never with global sync. This rules out *carried*
dirty output in this file. It cannot eliminate concurrent host load.
"""
import argparse
import json
import os
from pathlib import Path
import resource
import tempfile
import time
from types import SimpleNamespace

from paired import AB, GOLDEN, MiB, MODES, PINS, SIZES, d16, digest, require, summarize


def dirty():
    return {k.rstrip(":"): int(value) for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith(("Dirty:", "Writeback:")) for k, value, unit in [line.split()]}


def flush_result(path):
    start = time.monotonic_ns()
    with path.open("r+b") as output:
        os.fdatasync(output.fileno())
    return (time.monotonic_ns() - start) / 1e6


def repeat(args, work):
    grid = json.loads(args.grid.read_bytes())
    for label, (path, lock) in PINS.items():
        require(digest(path) == grid["sha256"][label] == lock, f"pin mismatch: {label}")
    files = {side: getattr(args, side).resolve(strict=True) for side in AB}
    for side, path in files.items():
        require(digest(path) == grid["sha256"][side], f"{side} binary changed")
    require(grid["sha256"]["runner"] == digest(Path(__file__).with_name("paired.py")),
            "paired runner changed")
    require((args.cpu, args.helper) == (grid["cpu"], grid["decoder_cpu"]), "affinity changed")
    require(not os.getenv("LD_PRELOAD"), "remove external interposition")
    d16.quiet(work, 320 * MiB)
    d16.meter(work)
    require(digest(work/"meter.c") == grid["sha256"]["meter_c"], "meter changed")
    cfg = SimpleNamespace(cpu=args.cpu, helper=args.helper, journal=None)
    expected = json.loads(GOLDEN.read_bytes())
    report = dict(grid_sha256=digest(args.grid), runner_sha256=digest(__file__),
                  process="encode", warmup_pairs=1, cases={})
    for mib in SIZES:
        n = 16 if mib == 64 else 24
        cells = grid["cases"][str(mib)]
        selected = [mode for mode in MODES if (mode == "url" and mib < 64) or
                    cells[mode]["arms"]["encode"]["summary"]["wall_reduction_pct"] <= -5]
        if not selected:
            continue
        d16.quiet(work, 320 * MiB)
        want = expected[str(mib)]
        with tempfile.TemporaryDirectory(dir=work) as temp:
            case = Path(temp)
            os.link(work/"meter", case/"meter")
            d16.materialize(case/"input.bin", mib, "binary", want["binary"])
            tests = report["cases"][str(mib)] = {}
            for mode in selected:
                pairs = []
                entry = tests[mode] = dict(pairs=pairs, load_start=os.getloadavg(), fdatasync=mib == 64)
                first = cells[mode]["arms"]["encode"]["pairs"][1]["order"]
                for i in range(n + 1):
                    order = first[::-1] if i % 2 else first
                    row = dict(index=i, order=order)
                    for side in order:
                        cfg.release = files[side]
                        before = dirty()
                        record = row[side] = d16.trial(cfg, case, mode, "encode", want)
                        record["before_kib"] = before
                        record["after_trial_kib"] = dirty()
                        if mib == 64:
                            record["post_trial_fdatasync_ms"] = flush_result(case/"out")
                            record["after_sync_kib"] = dirty()
                    pairs.append(row)
                entry["load_end"] = os.getloadavg()
                entry["summary"] = summarize(pairs, mib, want["binary"]["bytes"])
                for side in AB:
                    for key in ("user_s", "sys_s"):
                        values = [row[side]["process"]["encode"][key] for row in pairs[1:]]
                        entry["summary"][side][key] = d16.spread(values)
                d16.verify(case/"input.bin", want["binary"])
    for side, path in files.items():
        require(digest(path) == grid["sha256"][side], f"{side} binary changed")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("scratch", "grid", *AB):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--cpu", required=True, type=int)
    parser.add_argument("--helper", required=True, type=int)
    args = parser.parse_args()
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    require(soft == resource.RLIM_INFINITY or soft >= 96 * MiB, "insufficient output file limit")
    resource.setrlimit(resource.RLIMIT_FSIZE, (96 * MiB, hard))
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True), prefix="yv-d17-") as temp:
        print(json.dumps(repeat(args, Path(temp)), separators=(",", ":")))

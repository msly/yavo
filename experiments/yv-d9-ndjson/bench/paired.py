"""D9 Linux paired Release CLI meter. Run only after other builds and tests stop."""
import argparse
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import tempfile
import time

from freeze import BASE, GOLDEN, HERE, accept, d2, digest, require, space, validate

ARMS = ("d8", "candidate")
PAIRS = 8
d1 = d2.d1


def prepare(path):
    """Use D1's meter adaptation; the observer, not Yavo, uses host cc."""
    text = d1.METER.read_text()
    marker = 'open("/dev/null", O_RDONLY)'
    require(text.count(marker) == 1, "unexpected meter")
    subprocess.run(["cc", "-std=c17", "-O2", "-x", "c", "-", "-o", path],
                   input=text.replace(marker, "dup(STDIN_FILENO)").encode(), check=True)


def summarize(rows, cases):
    summary = {}
    for name, case in cases.items():
        pairs = [row for row in rows if row["case"] == name]
        require(len(pairs) == PAIRS, name)
        for index, row in enumerate(pairs):
            require(row["pair"] == index + 1 and row["order"] == list(ARMS[::-1 if index % 2 else 1]),
                    "wrong order or incomplete pair")
        all_rows = [row[k] for row in pairs for k in ARMS]
        stats = {k: {field: d1.stats([row[k][field] for row in pairs])
                     for field in ("ms", "rss_kib")} for k in ARMS}
        for arm in ARMS:
            stats[arm]["MiB_per_s"] = case["bytes"] * 1000 / (1024**2 * stats[arm]["ms"]["median"])
        a, b = (stats[k]["ms"]["median"] for k in ARMS)
        old, new = (stats[k]["rss_kib"]["median"] for k in ARMS)
        change = [100 * (r["candidate"]["ms"] / r["d8"]["ms"] - 1) for r in pairs]
        wins, losses = sum(x < 0 for x in change), sum(x > 0 for x in change)
        stats.update(median_ms_change_pct=100 * (b / a - 1),
                     paired_change_pct=statistics.median(change), faster=wins, slower=losses,
                     time_target=b <= .8 * a and wins >= 7,
                     slow_flag=b > 1.08 * a and losses >= 7,
                     rss_flag=new > 1.1 * old and new > old + 256,
                     rss_complete=all(t["rss_kib"] > 0 for t in all_rows),
                     high_mad=any(stats[k]["ms"]["mad"] > .10 * stats[k]["ms"]["median"]
                                  for k in ARMS),
                     other_busy_over_half_core=sum(t["other_busy_cores"] > .5 for t in all_rows),
                     build_overlap=sum(bool(t["foreign_builds"]) for t in all_rows))
        summary[name] = stats
    return summary


def run(args, scratch):
    truth = json.loads((HERE / "d8-linux-x64.json").read_text())
    require(truth["base"] == BASE and digest(GOLDEN) == truth["golden"], "changed truth")
    cases = validate(args.inputs)
    for name in cases:
        (scratch / name).hardlink_to(args.inputs / name)
    binaries = {k: getattr(args, k).resolve(strict=True) for k in ARMS}
    meter = scratch / "meter"
    prepare(meter)
    checks = {k: accept(v, args.inputs) for k, v in binaries.items()}
    for k, check in checks.items():
        for field in ("checks", "stdout"):
            require(check[field] == truth[field], f"{k}: D8 behavior mismatch")
        d2.run_once(binaries[k], scratch, "64MiB", cases["64MiB"], d2.CAP)
    affinity = os.sched_getaffinity(0)
    cpu = args.cpu if args.cpu is not None else max(affinity)
    require(cpu in affinity, "CPU not allowed")
    if len(affinity) > 1:
        os.sched_setaffinity(0, affinity - {cpu})
    require(not d1.foreign(), "finish concurrent builds before starting")
    report = dict(schema="yv-d9-pairs/1", base=BASE, golden=digest(GOLDEN),
                  checks=checks, original_d8_binary=checks["d8"]["executable"] == truth["executable"],
                  cpu=cpu, kernel=platform.release(), cpu_model=d1.perf.host_record()["cpu_model"],
                  meter=digest(meter), meter_source=digest(d1.METER),
                  harness=digest(__file__), d2_sample=digest(d2.__file__),
                  input_bytes={k: v["bytes"] for k, v in cases.items()},
                  rlimit_as_64MiB_preflight=d2.CAP, started_unix_ns=time.time_ns(),
                  warmups=[], samples=[])
    for i in range(PAIRS + 1):
        # Rotate workload order. Alternate the leading arm independently of workload.
        names = list(cases)
        for name in names[i:] + names[:i]:
            order = list(ARMS[::-1 if i and i % 2 == 0 else 1])
            row = dict(case=name, pair=i, order=order)
            for arm in order:
                space(scratch)
                item = d2.sample(binaries[arm], scratch, meter, cpu, name, cases[name])
                # d2.sample has already checked status, exact stderr, bytes and SHA.
                reading = json.loads((scratch / "usage").read_text())
                item.update(user_s=reading["rusage"]["user_seconds"],
                            system_s=reading["rusage"]["system_seconds"],
                            exit=reading["exit_code"], stdout=cases[name]["stdout"],
                            stderr=cases[name]["stderr"])
                row[arm] = item
            report["samples" if i else "warmups"].append(row)
        print("warmups" if not i else f"pair {i}/{PAIRS}", flush=True)
    report.update(finished_unix_ns=time.time_ns(), summary=summarize(report["samples"], cases))
    require(validate(args.inputs) == cases and digest(meter) == report["meter"], "changed bindings")
    for k, binary in binaries.items():
        require(digest(binary) == checks[k]["executable"], "binary changed")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("inputs", "d8", "candidate", "report"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--cpu", type=int)
    args = parser.parse_args()
    require(not args.report.exists(), "output exists")
    space(args.inputs.parent)
    with tempfile.TemporaryDirectory(dir=args.inputs.parent) as temp:
        result = run(args, Path(temp))
    with args.report.open("x") as dst:
        json.dump(result, dst, indent=2)
        dst.write("\n")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()

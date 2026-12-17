"""Prepare a D1-vs-D2 same-source pair from two verified frozen preparations."""
import argparse
import json
from pathlib import Path
import shutil

from verify import d1, require

D1 = "d4180c7c2449c3c5922bafd5f2ed3755159a85a8"
SOURCE = "48d1409c7974e7cee728e01abc6ac23e7e1979b1727311e24846854dbc9547ff"


def load(folder):
    record = json.loads((folder / "pair.json").read_bytes())
    d1.verify_pair(folder, record)
    require(record["baseline"] == d1.BASE, "wrong original baseline")
    require(record["arms"]["before"]["source"] == d1.BASE_SOURCE, "not the legacy log CLI")
    require(record["arms"]["after"]["source"] == SOURCE, "not the D1 log CLI")
    return record


def compose(prev, curr, dest):
    require(d1.perf.digest(d1.cases.GOLDEN) == d1.GOLDEN, "changed D1 oracle")
    old, new = load(prev), load(curr)
    require(old["zig"] == new["zig"], "different Zig versions")
    require(old["arms"]["after"]["argv"] == new["arms"]["after"]["argv"],
            "different build options")
    dest.mkdir()
    shutil.copyfile(curr / "meter", dest / "meter")
    (dest / "meter").chmod(0o500)
    shutil.copytree(curr / "cases", dest / "cases")
    pair = dict(new, baseline=D1, arms={})
    for arm, source, record in (("before", prev, old), ("after", curr, new)):
        work = dest / arm
        work.mkdir()
        for path in ("main.yv", "log-stats"):
            shutil.copy2(source / "after" / path, work / path)
        passed = d1.cases.check(work / "log-stats", dest / "cases")
        pair["arms"][arm] = dict(record["arms"]["after"], correctness=passed)
    d1.verify_pair(dest, pair)
    d1.perf.save(dest / "pair.json", pair)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("d1_pair", "d2_pair", "new_dir"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    compose(args.d1_pair.resolve(), args.d2_pair.resolve(), args.new_dir.resolve())

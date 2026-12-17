"""Unfiltered ordinary-check follow-up after a noisy eight-pair observation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import paired as p

SOURCE = Path(__file__).with_name("paired-linux-x64.json")
SHA = "c994a94e13d2d6b8253763319daac3b03421d557f6c7e959dd4766f805ac9111"
N = 32


def main():
    old, new, scratch = map(lambda s: Path(s).resolve(), sys.argv[1:])
    p.require(p.perf.digest(SOURCE) == SHA, "original evidence mismatch")
    reference = json.loads(SOURCE.read_text())
    os.sched_setaffinity(0, set(reference["cpu"]))
    programs = {p.OLD: old, p.NEW: new}
    for k, program in programs.items():
        p.require(p.identity(program, program.parent / "receipt.json") == reference["executables"][k],
                  "compiler or receipt mismatch")
    result = {"schema": "yv-d12-ordinary-check-followup/1", "original_report_sha256": SHA,
              "harness": p.perf.digest(__file__), "cpu": sorted(os.sched_getaffinity(0)),
              "warm_pairs": p.WARM, "retained_pairs": N, "fields": reference["fields"],
              "load_start": os.getloadavg(), "cases": {}}
    p.quiet(scratch)
    with tempfile.TemporaryDirectory(prefix="d12-controls-", dir=scratch) as path:
        root = Path(path)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("YAVO_", "ZIG_"))}
        env.update(TMPDIR=str(root))
        subprocess.run(["cc", "-O2", "-std=c17", p.d11.METER, "-o", root / "meter"], check=True, env=env)
        p.require(p.perf.digest(root / "meter") == reference["meter"], "meter mismatch")
        for idx, (key, data) in enumerate([("generated-1024/ordinary_check", p.d11.generated(1024)),
                                           ("log-stats/check", p.APP.read_bytes())]):
            ref = reference["cases"][key]
            file = root / ref["argv"][1]
            file.write_bytes(data)
            case = p.validate(ref["argv"], 0, b"", b"", root)
            p.require(case == {k: ref[k] for k in case}, "reference input or result changed")
            original = p.d11.details(file)
            rows = []
            for i in range(N + p.WARM):
                p.quiet(root)
                order = [p.OLD, p.NEW] if (idx + i) % 2 == 0 else [p.NEW, p.OLD]
                row = {"first": order[0]}
                for arm in order:
                    row[arm] = p.sample(root, programs[arm], root, case, env, set())
                if i >= p.WARM:
                    rows.append(row)
            p.require(p.d11.details(file) == original, "mutated input")
            result["cases"][key] = dict(case, samples=rows, summary=p.summary(rows))
        p.quiet(root)
    result["load_end"] = os.getloadavg()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

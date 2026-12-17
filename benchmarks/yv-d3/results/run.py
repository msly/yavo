"""Compare public output to the locked fixture and observe dynamic call counts."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
origin = Path(__file__).resolve().parent

binary = origin / "search-release"
counter = origin / "count.so"
pin = "0e5126806e07172a16c6f7259c2820bb056377015832ef0fa639af9c46e33074"
frozen = "c7a0ec46f46e3652582a96844eca52fb5d096807de7e12fab81a0d2afcf0fd75"

def sha(path):
    return sha256(path.read_bytes()).hexdigest()

def observe(folder, spec, j, counts):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LD_", "YAVO_", "ZIG_"))}
    fd = os.memfd_create("yv-d3-count")
    try:
        if counts:
            env.update(LD_PRELOAD=str(counter), YV_PROFILE_FD=str(fd))
        p = subprocess.run([binary, "-j", str(j), *spec["args"]], cwd=folder, env=env,
                           pass_fds=(fd,) if counts else (), capture_output=True, timeout=30)
        assert p.returncode == spec["exit"] and p.stderr == spec["stderr"].encode()
        assert len(p.stdout) == spec["stdout_bytes"] and sha256(p.stdout).hexdigest() == spec["stdout"]
        result = dict(jobs=j, stdout_sha256=spec["stdout"], exit=p.returncode)
        if counts:
            slots = {}
            os.lseek(fd, 0, os.SEEK_SET)
            with os.fdopen(fd, "r", closefd=False) as stream:
                for line in stream:
                    k, metric, n = line.split()
                    slots.setdefault(k, {})[metric] = int(n)
            assert sorted(slots) == [str(i) for i in range(1 if j == 1 else j + 1)], slots
            main = slots["0"]
            total = {k: sum(s[k] for s in slots.values()) for k in main}
            result.update(main=main, total=total, worker_slots=[slots[k] for k in sorted(slots) if k != "0"])
        return result
    finally:
        os.close(fd)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path, required=True,
                    help="D3 checkout root containing benchmarks/yv-d3")
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    out = args.output
    source = args.source.resolve() / "benchmarks/yv-d3"
    sys.path.insert(0, str(source))
    import fixtures as fx
    assert not out.exists()
    assert sha(binary) == pin and sha(source / "golden.json") == frozen
    specs = json.loads((source / "golden.json").read_bytes())["workloads"]["tree"]
    report = dict(schema="yv-d3-elf-call-counts/1", same_release=pin, golden=frozen, tree=specs,
                  counter_source=sha(origin/"count.c"), counter_elf=sha(counter),
                  driver=sha(Path(__file__)), platform=platform.platform(),
                  note="Counts at libc dynamic symbols; no timings and no internal futex or syscall coverage",
                  uninstrumented=[], instrumented=[])
    with TemporaryDirectory(dir=origin) as temp:
        folder = Path(temp)
        assert fx.describe("tree", folder) == specs
        for j in (1, 4):
            report["uninstrumented"].append(observe(folder, specs["rows"], j, False))
        for i in range(3):
            for j in ((1, 4) if i % 2 == 0 else (4, 1)):
                report["instrumented"].append(observe(folder, specs["rows"], j, True))
    with out.open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
        f.write("\n")

if __name__ == "__main__":
    main()

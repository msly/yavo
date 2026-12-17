"""Optional second application: repeat exact Release CLI on its own loopback port."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from statistics import median, quantiles
import subprocess
import time
p = argparse.ArgumentParser(description=__doc__)
p.add_argument("d8", type=lambda v: Path(v).resolve(strict=True))
p.add_argument("candidate", type=lambda v: Path(v).resolve(strict=True))
p.add_argument("--cpu", type=int)
a = p.parse_args()
if a.cpu is not None:
    os.sched_setaffinity(0, {a.cpu})
want = '你好，"Yavo" 👋\n'.encode()
files = dict(d8=a.d8, d9=a.candidate)
def launch(path):
    start = time.perf_counter_ns()
    r = subprocess.run([path], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    elapsed = (time.perf_counter_ns() - start)/1e6
    assert (r.returncode, r.stdout, r.stderr) == (0, want, b''), (r.returncode, r.stdout, r.stderr)
    return elapsed
for f in files.values():
    for n in range(4):
        launch(f)
results = []
for n in range(12):
    order = list(files)[::(1 if n % 2 == 0 else -1)]
    samples = {k:[launch(files[k]) for _ in range(16)] for k in order}
    results.append(dict(order=order, samples_ms=samples,
                         ratio=median(samples['d9'])/median(samples['d8'])))
summary = {k: [median([median(r['samples_ms'][k]) for r in results]),
               *[quantiles([median(r['samples_ms'][k]) for r in results], method='inclusive')[i] for i in (0,2)]]
           for k in files}
print(json.dumps(dict(executable_sha256={k:hashlib.sha256(f.read_bytes()).hexdigest() for k,f in files.items()},
   stdout_sha256=hashlib.sha256(want).hexdigest(), cpu=sorted(os.sched_getaffinity(0)),
   median_q1_q3_ms=summary, paired_change_pct=(median([r['ratio'] for r in results])-1)*100,
   candidate_wins=sum(r['ratio']<1 for r in results), pairs=results), indent=2))

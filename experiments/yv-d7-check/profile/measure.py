"""Fresh-process a146b90 differential profile for D5 versus D6 source trees."""
from pathlib import Path
from hashlib import sha256
from time import perf_counter_ns
from statistics import median
import argparse, json, os, subprocess

ap = argparse.ArgumentParser(description=__doc__)
for key in ('stock', 'instrumented', 'd5', 'd6'):
    ap.add_argument(key, type=Path)
ap.add_argument('--cpu', type=int)
ap.add_argument('--rounds', type=int, default=24)
a = ap.parse_args()
if a.rounds < 12:
    raise SystemExit('minimum 12 rounds')
if a.cpu is not None:
    os.sched_setaffinity(0, {a.cpu})
os.environ['YAVO_NO_CACHE'] = '1'
stock, profile = a.stock.resolve(strict=True), a.instrumented.resolve(strict=True)
roots = {'D5': a.d5.resolve(strict=True), 'D6': a.d6.resolve(strict=True)}
def digest(path):
    return sha256(path.read_bytes()).hexdigest()
if digest(stock) != 'ca5c1c624aaacfa33a736adcc839175d5d4a44eab1db855a42b65fb3e764153f':
    raise SystemExit('expected exact D6 stock compiler')
def once(binary, args, cwd):
    start = perf_counter_ns()
    p = subprocess.run([binary, *args], cwd=cwd, capture_output=True,
                       stdin=subprocess.DEVNULL, check=True)
    end = perf_counter_ns()
    if binary == stock:
        if p.stderr: raise ValueError(p.stderr)
        return end - start
    if p.stdout: raise ValueError(p.stdout)
    raw = [list(map(int, line.split())) for line in p.stderr.splitlines()]
    if len(raw) != 15: raise ValueError(raw)
    ns, n = zip(*raw)
    unaccounted_load = ns[2] - sum(ns[3:8])
    return dict(command=ns[0], root_read=ns[1], dependency_reads=ns[7],
                std_read=ns[6], import_bookkeeping=unaccounted_load,
                lex=ns[3], parser=ns[4]+ns[5], type_registry=ns[9],
                checking_setup=ns[8]-ns[9]-ns[12]-ns[13],
                checked_bodies_and_emit=ns[12], final_C_layout_and_emit=ns[13],
                other_command=ns[0] - ns[1] - ns[2] - ns[8],
                nested_emitBlock=ns[10], modules=n[4], embedded=n[6], bodies=n[10])

def stats(values):
    m = median(values)
    return dict(median_us=round(m/1000, 3), mad_us=round(median(abs(x-m) for x in values)/1000, 3))

out = dict(cpu=a.cpu, rounds=a.rounds, load_before=os.getloadavg(), stock_sha256=digest(stock),
           instrumented_sha256=digest(profile), applications={})
for name in ('yv-search', 'process-batch'):
    source = Path('examples')/name/'main.yv'
    result = out['applications'][name] = {}
    for label, cwd in roots.items():
        result[label] = dict(entry_sha256=digest(cwd/source), raw=[])
    for i in range(-3, a.rounds):
        for key in (tuple(roots) if i%2==0 else tuple(reversed(roots))):
            root = roots[key]
            args = ['check', str(source)]
            samples = once(profile, args, root)
            samples.update(stock_wall=once(stock, args, root),
                           stock_version_wall=once(stock, ['--version'], root))
            if i >= 0: result[key]['raw'].append(samples)
    for label in roots:
        entries = result[label]['raw']
        result[label]['summary'] = {}
        for key in entries[0]:
            values = [r[key] for r in entries]
            if key in ('modules','embedded','bodies'):
                assert len(set(values)) == 1
                result[label]['summary'][key] = values[0]
            else:
                result[label]['summary'][key] = stats(values)
    result['paired_delta'] = {}
    for k in result['D5']['raw'][0]:
        if k not in ('modules','embedded','bodies'):
            deltas = [b[k]-a[k] for a,b in zip(result['D5']['raw'], result['D6']['raw'])]
            result['paired_delta'][k] = stats(deltas)
out['load_after'] = os.getloadavg()
print(json.dumps(out, sort_keys=True, indent=2))

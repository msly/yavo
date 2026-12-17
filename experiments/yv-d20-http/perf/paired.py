#!/usr/bin/env python3
"""Paired local CLI wall time; only already-built D20 old/new example binaries."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics as s
import subprocess

TRIALS=12
RUNS=8
WANTS={
    "get": '你好，"Yavo" 👋\n'.encode(),
    "rest": {"key":"例/+ ?", "value":"你好，Yavo!", "tags":["a+b c", "二&=🚲"]},
}

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def sample(binary, app, meter, scratch):
    report, out, err = [scratch / x for x in ("report.json", "stdout", "stderr")]
    subprocess.run([meter, report, out, err, "12", "--", binary], check=True, timeout=15)
    data=json.loads(report.read_text())
    buf=out.read_bytes()
    assert data["exit_code"]==0 and not data["timed_out"] and not err.read_bytes()
    assert (buf if app=="get" else json.loads(buf))==WANTS[app], (app,buf)
    usage=data["rusage"]
    return dict(wall_ms=data["elapsed_seconds"]*1000,user_ms=usage["user_seconds"]*1000,
                sys_ms=usage["system_seconds"]*1000,rss_kib=usage["maxrss_kib"],
                supervisor_rss_before_fork_bytes=data["supervisor_rss_before_fork_bytes"],
                output_sha256=hashlib.sha256(buf).hexdigest())

def spread(values):
    m=s.median(values)
    return dict(median=m,mad=s.median(abs(x-m) for x in values),min=min(values),max=max(values))

def run(old,new,app,meter,scratch):
    binaries={"old":old.resolve(strict=True),"new":new.resolve(strict=True)}
    hashes={k:digest(p) for k,p in binaries.items()}
    pairs=[]
    for p in range(TRIALS+1):
        order=["old","new"] if p%2 else ["new","old"]
        row={"order":order,"warmup":p==0,"measure":{}}
        for side in order:
            row["measure"][side]=[sample(binaries[side],app,meter,scratch) for _ in range(RUNS)]
        # Truth includes the exact output bytes, not only the parsed JSON.
        assert len({z["output_sha256"] for side in order for z in row["measure"][side]})==1
        pairs.append(row)
    assert all(digest(p)==hashes[k] for k,p in binaries.items())
    blocks={k:[[x["wall_ms"] for x in p["measure"][k]] for p in pairs[1:]] for k in binaries}
    stats={k:dict(wall_ms=spread([s.median(x) for x in blocks[k]]),
                  rss_peak_kib=max(s["rss_kib"] for p in pairs[1:] for s in p["measure"][k]))
           for k in binaries}
    deltas=[1e2*(s.median(b)/s.median(a)-1) for a,b in zip(blocks["old"],blocks["new"])]
    stats["paired_new_minus_old_pct"]=spread(deltas)
    return dict(hashes=hashes,summary=stats,all_pairs=pairs)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old_get",type=Path)
    parser.add_argument("new_get",type=Path)
    parser.add_argument("old_rest",type=Path)
    parser.add_argument("new_rest",type=Path)
    parser.add_argument("--meter", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--cpu",type=int,default=7)
    a=parser.parse_args()
    assert platform.system()=="Linux"
    assert a.cpu in os.sched_getaffinity(0)
    os.sched_setaffinity(0,{a.cpu})
    data=dict(cpu=a.cpu,kernel=platform.release(),runs_per_block=RUNS,retained_pairs=TRIALS,
              load_before=os.getloadavg(),meter_sha256=digest(a.meter))
    data["get"]=run(a.old_get,a.new_get,"get",a.meter.resolve(),a.scratch.resolve())
    data["rest"]=run(a.old_rest,a.new_rest,"rest",a.meter.resolve(),a.scratch.resolve())
    data["load_after"]=os.getloadavg()
    print(json.dumps(data,indent=2))

if __name__=="__main__":
    main()

#!/usr/bin/env python3
"""Compare frozen D26 text, JSON and generated C without a full checkout."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile

BASE = "444fba6acbbbcc8fd159d158e644d52ce2de876e"
TREE = BASE + ":selfhost/tests"
ROOT = Path(__file__).resolve().parents[2]
GIT = ["git", "-C", ROOT]
ID = "modules_ambiguous_type"
PREFIX = "type 'Rect' is ambiguous; qualify it with its module name"
SUFFIX = "; candidates: 'geom.Rect', 'other.Rect'"

def digest(data):
    return sha256(data).hexdigest()

def record(**row):
    print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)

def budget(path, extra=0):
    fs = os.statvfs(path)
    if fs.f_bavail * fs.f_frsize < 3_100_000_000 or fs.f_favail < 150_145 + extra:
        raise RuntimeError("insufficient free bytes or inodes for low-space corpus")

def blob(git, path):
    git.stdin.write(f"{TREE}/{path}\n".encode())
    git.stdin.flush()
    _, kind, size = git.stdout.readline().split()
    if kind != b"blob":
        raise ValueError(path)
    data = git.stdout.read(int(size))
    if len(data) != int(size) or git.stdout.read(1) != b"\n":
        raise IOError(path)
    return data

def run(c, work, *args):
    p = sp.run([c, *args], cwd=work, capture_output=True, timeout=30)
    return p.returncode, p.stdout, p.stderr

def fp(result):
    rc, out, err = result
    return [rc, digest(out), digest(err)]

def plain(result):
    rc, out, err = result
    return [rc,out.decode(errors="replace"),err.decode(errors="replace")]

def allowed_diagnostic(check, after, text, after_text):
    c0,o0,e0=check
    c1,o1,e1=after
    before, new = json.loads(o0), json.loads(o1)
    a,b = before["diagnostics"],new["diagnostics"]
    if c0!=1 or c0!=c1 or e0!=e1 or e0 or len(a)!=1 or len(b)!=1:
        return False
    if a[0]["code"]!="E0010" or a[0]["message"]!=PREFIX or b[0]["message"]!=PREFIX+SUFFIX:
        return False
    b[0]["message"]=PREFIX
    return before==new and after_text==(text[0],text[1],text[2].replace(PREFIX.encode(),(PREFIX+SUFFIX).encode(),1))

def compare(work, compilers, case, name, source_hash):
    checks=[run(exe,work,"check",name,"--json") for exe in compilers]
    texts=[run(exe,work,"check",name) for exe in compilers]
    exact=checks[0]==checks[1] and texts[0]==texts[1]
    intended=case["id"]==ID and allowed_diagnostic(*checks,*texts)
    expect=case["kind"] in ("run","panic")
    row=dict(id=case["id"],file=case["file"],kind=case["kind"],source_sha256=source_hash,
             exact=exact,intended=intended,check=[fp(x) for x in checks],
             text=[fp(x) for x in texts],registry_status_match=checks[0][0]==int(not expect))
    if not exact:
        row["detail"]=dict(check=[plain(x) for x in checks],text=[plain(x) for x in texts])
    if expect or checks[0][0]==0 or checks[1][0]==0:
        target=work/"out.c"
        emit=[]
        for exe in compilers:
            res=run(exe,work,"emit-c",name,"-o",target.name)
            content=target.read_bytes() if target.exists() else b""
            target.unlink(missing_ok=True)
            emit.append((res,content))
        row.update(emit_exact=emit[0]==emit[1],emit=[fp(z[0])+[digest(z[1])] for z in emit],
                   emitted_success=bool(emit[0][1]) and emit[0][0][0]==0)
    return row

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("old",type=Path)
    p.add_argument("new",type=Path)
    p.add_argument("--scratch",type=Path,required=True)
    args=p.parse_args()
    compilers=[q.resolve(strict=True) for q in (args.old,args.new)]
    registry=sp.check_output([*GIT,"show",TREE+"/cases.json"])
    cases=json.loads(registry)["cases"]
    entries={Path(c["file"]) for c in cases}
    groups={q.parts[0] for q in entries}
    tree=sp.check_output([*GIT,"ls-tree","-r","--name-only",TREE]).decode().splitlines()
    sources={Path(s) for s in tree if s.endswith(".yv") and s.split("/")[0] in groups}
    dirs={par for src in sources for par in src.parents}
    helpers=sources-entries
    peak=len(dirs)+len(helpers)+2
    assert len(entries)==len(cases)==2241 and entries<=sources and peak<=100
    record(base=BASE, cases=len(cases), registry_sha256=digest(registry),
           compiler_sha256=[digest(q.read_bytes()) for q in compilers], scratch_inodes=peak)
    budget(args.scratch,peak)
    stats=Counter()
    with tempfile.TemporaryDirectory(dir=args.scratch,prefix="d27-corpus-") as dest, \
            sp.Popen([*GIT,"cat-file","--batch"],stdin=sp.PIPE,stdout=sp.PIPE) as batch:
        work=Path(dest)
        os.environ["TMPDIR"]=str(work)
        for d in sorted(dirs):
            (work/d).mkdir(exist_ok=True,parents=True)
        for helper in sorted(helpers):
            (work/helper).write_bytes(blob(batch,helper))
        for case in cases:
            budget(work)
            name=case["file"]
            source=blob(batch,name)
            if "source_prefix" in case:
                source=blob(batch,Path(case["source_prefix"]).relative_to("tests"))+source
                name="input.yv"
            assert not (work/name).exists(), name
            (work/name).write_bytes(source)
            row=compare(work,compilers,case,name,digest(source))
            (work/name).unlink()
            stats["checked"]+=1
            stats["exact"]+=row["exact"]
            stats["intended"]+=row["intended"]
            stats["unexpected"]+=not (row["exact"] or row["intended"])
            stats["registry_status_match"]+=row["registry_status_match"]
            if "emit_exact" in row:
                stats["emit_checked"]+=1
                stats["emit_exact"]+=row["emit_exact"]
                stats["emitted_success"]+=row["emitted_success"]
            record(**row)
    ok=(stats["checked"]==2241 and stats["intended"]==1 and stats["unexpected"]==0
        and stats["emit_checked"]==stats["emit_exact"])
    record(summary=stats,passed=ok,exclusions=0)
    return not ok

if __name__=="__main__":
    raise SystemExit(main())

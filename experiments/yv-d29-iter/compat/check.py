#!/usr/bin/env python3
"""Exercise old valid programs with real Zig driver against both compilers."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess as sp
import tempfile

P=Path(__file__).resolve().parent
a=argparse.ArgumentParser(description=__doc__)
a.add_argument("public",type=Path)
a.add_argument("candidate",type=Path)
a.add_argument("--scratch",type=Path,required=True)
args=a.parse_args()
old,new=[p.resolve(strict=True) for p in (args.public,args.candidate)]
def sha(b):
    return hashlib.sha256(b).hexdigest()
report=[]
with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True),prefix="compat-") as dest:
    wd=Path(dest)
    (wd/"maker.yv").write_bytes((P/"maker.yv").read_bytes())
    for path in (P/"from-slice.yv",P/"from-module.yv"):
        raw=path.read_bytes()
        assert raw.count(b"iter.nextAdjacent(")==1
        for arm,compiler,source,ok in (
            ("public",old,raw,True),("candidate",new,raw,False),
            ("candidate-explicit",new,raw.replace(b"iter.nextAdjacent(",b"iter.nextAdjacent[int]("),True)):
            (wd/path.name).write_bytes(source)
            c=wd/"out.c"; binary=wd/"out"
            c.unlink(missing_ok=True); binary.unlink(missing_ok=True)
            def run(*cmd):
                return sp.run(cmd,cwd=wd,capture_output=True,timeout=45)
            txt=run(compiler,"check",path.name)
            machine=run(compiler,"check",path.name,"--json")
            emit=run(compiler,"emit-c",path.name,"-o","out.c")
            build=run(compiler,"build",path.name,"-o","out","--release")
            j=json.loads(machine.stdout)
            assert j["source_sha256"]==sha(source) and machine.returncode==int(not ok) and not machine.stderr
            proof=dict(arm=arm,case=path.name,source_sha256=sha(source),check_sha256=sha(machine.stdout))
            if ok:
                assert not j["diagnostics"] and all((x.returncode,x.stdout,x.stderr)==(0,b"",b"") for x in (txt,emit,build))
                runtime=run(binary)
                assert (runtime.returncode,runtime.stdout,runtime.stderr)==(0,b"2\n4\n",b"")
                proof.update(c_sha256=sha(c.read_bytes()),stdout=runtime.stdout.decode())
            else:
                d,=j["diagnostics"]
                assert d["code"]=="E0001" and "cannot infer every type argument" in d["message"],j
                assert all(x.returncode==1 and not x.stdout and x.stderr==txt.stderr for x in (txt,emit,build))
                assert not c.exists() and not binary.exists()
                proof.update(diagnostic=d,text=txt.stderr.decode())
            report.append(proof)
print(json.dumps(dict(public=sha(old.read_bytes()),candidate=sha(new.read_bytes()),cases=report),indent=2))

#!/usr/bin/env python3
"""Build a disposable receiverType look-ahead and prove its first-error regression."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

here=Path(__file__).resolve().parent
repo=here.parents[2]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("compiler",type=Path)
p.add_argument("--scratch",type=Path,required=True)
args=p.parse_args()
old=args.compiler.resolve(strict=True)
scratch=args.scratch.resolve(strict=True)
def run(argv,wd,timeout=30):
    return sp.run(argv,cwd=wd,capture_output=True,timeout=timeout)
def okay(argv,wd,timeout=90):
    res=run(argv,wd,timeout)
    assert res.returncode==0,(argv,res.stdout[-2000:],res.stderr[-2000:])
    return res
def digest(path):return sha256(path.read_bytes()).hexdigest()
with tempfile.TemporaryDirectory(dir=scratch,prefix="rejected-lookahead-") as tmp:
    work=Path(tmp)
    src=work/"selfhost";src.mkdir()
    for f in (repo/"selfhost").glob("*.yv"):
        shutil.copyfile(f,src/f.name)
    code=src/"codegen.yv"; data=code.read_text()
    start=data.index("fn sliceElementHint("); stop=data.index("\nfn prepareFunction(",start)
    fn=data[start:stop]
    assert fn.count("reg: Registry, id: int, depth: int")==1
    fn=fn.replace("reg: Registry, id: int, depth: int","reg: inout Registry, id: int, depth: int")
    fn=fn.replace("sliceElementHint(g, p, ts, reg,", "sliceElementHint(g, p, ts, &reg,")
    anchor="    let e = p.expressions[unparenthesized(p, id)]\n"
    assert fn.count(anchor)==1
    fn=fn.replace(anchor,anchor+"""    // DO NOT SHIP: this query can register and diagnose before actual argument checks.
    if e.kind == .Call || e.kind == .Method {
        let speculative = receiverType(g, p, ts, &reg, id, depth + 1)
        if speculative.kind == .Slice || speculative.kind == .Vec {
            return types.element(reg, speculative)
        }
    }
""")
    after=data[stop:]
    needle="sliceElementHint(g, p, ts, reg, p.lists[e.argStart + i], 0)"
    assert after.count(needle)==1
    code.write_text(data[:start]+fn+after.replace(needle,needle.replace("ts, reg","ts, &reg")))
    c=work/"unsafe.c"; experimental=work/"unsafe-yavo"
    okay([old,"emit-c","main.yv","-o",c],src)
    okay(["cc","-std=c17","-O0","-fno-strict-aliasing","-DYV_ALLOC_CHECK","-I",repo/"compiler/runtime",
          c,"-lm","-pthread","-o",experimental],work)
    witness=(here/"inferred.yv").read_bytes()
    rows={}
    for name,exe,explicit in [("current_no_hint",old,False),("concrete_order",old,True),
                              ("speculative_order",experimental,False),("speculative_explicit",experimental,True)]:
        f=work/"entry.yv"
        f.write_bytes(witness.replace(b"    consume(",b"    consume[String](") if explicit else witness)
        result=run([exe,"check","entry.yv","--json"],work)
        parsed=json.loads(result.stdout)
        assert result.returncode==1 and not result.stderr and parsed["source_sha256"]==digest(f)
        diagnostic,=parsed["diagnostics"]
        emitted=work/"must-not-write.c"
        assert not emitted.exists()
        result=run([exe,"emit-c","entry.yv","-o",emitted],work)
        assert result.returncode==1 and not emitted.exists() and not result.stdout
        msg=result.stderr.decode()
        assert f':{diagnostic["line"]}:{diagnostic["column"]}: {diagnostic["code"]}: {diagnostic["message"]}' in msg
        rows[name]=dict(code=diagnostic["code"],message=diagnostic["message"],line=diagnostic["line"],
                        column=diagnostic["column"],emit=msg,source=digest(f))
    assert rows["current_no_hint"]["code"]=="E0001" and "cannot infer" in rows["current_no_hint"]["message"]
    assert rows["concrete_order"]["code"]=="E0010" and "missing" in rows["concrete_order"]["message"]
    assert rows["concrete_order"]==rows["speculative_explicit"]
    # The prior real argument error is masked by premature registration.
    assert "Copy" in rows["speculative_order"]["message"] and "missing" not in rows["speculative_order"]["message"]
    print(json.dumps(dict(base=digest(old),speculative_source=digest(code),unsupported=True,cases=rows),indent=2))

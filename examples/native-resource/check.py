#!/usr/bin/env python3
"""Offline real native-build, group/ownership refusals and exact resource drops."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import time

HERE = Path(__file__).resolve().parent
GROUPS = ["--resource","yavo_native_buffer","--resource","yavo_native_file"]
OBJS = ["--object","objects/buffer.o","--object","objects/file.a"]
NORMAL = """B:opened:254
B:drop:254
B:opened:2
B:opened:3
F:one:2
F:drop:2:1
F:one:3
F:two:3
F:drop:3:2
F:one:1
F:two:1
B:opened:7
B:drop:7
B:opened:8
B:drop:8
F:drop:1:2
B:drop:2
B:drop:3
""".encode()

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for item in ("compiler","zig","work"):
        p.add_argument("--"+item,type=Path,required=True)
    a=p.parse_args()
    work=a.work.resolve()
    work.mkdir()
    for d in ("objects","out","tmp"): (work/d).mkdir()
    for name in ("main.yv","lowfd.yv","api.yv","file.c","buffer.c"):
        shutil.copyfile(HERE/name,work/name)
    (work/"payload.bin").write_bytes(bytes([0,255,10,65]))
    compiler,zig=a.compiler.resolve(),a.zig.resolve()
    env=dict(os.environ,YAVO_HOME=str(zig.parent.parent.parent),
             TMPDIR=str(work/"tmp"),TEMP=str(work/"tmp"),TMP=str(work/"tmp"),YAVO_NO_CACHE="1")
    env.pop("YAVO_CC",None)
    env.setdefault("ZIG_LOCAL_CACHE_DIR",str(work/"zig-local"))
    env.setdefault("ZIG_GLOBAL_CACHE_DIR",str(work/"zig-global"))
    rows=[]
    report={"compiler":digest(compiler),"zig":digest(zig),"rows":rows,"passed":False}
    def save():
        (work/"receipt.json").write_text(json.dumps(report,indent=2)+"\n")
    def run(label,argv,exit=0,diag=None,stdout=None,stderr=None,limit=None):
        command=list(map(str,argv));start=time.monotonic()
        def rlimit(): resource.setrlimit(resource.RLIMIT_NOFILE,(limit,limit))
        proc=subprocess.run(command,cwd=work,env=env,capture_output=True,timeout=180,
                            preexec_fn=rlimit if limit is not None else None)
        success=(proc.returncode==exit and (diag is None or diag.encode() in proc.stderr)
                 and (stdout is None or stdout==proc.stdout) and (stderr is None or stderr==proc.stderr))
        rows.append({"label":label,"argv":command,"exit":proc.returncode,"elapsed_seconds":time.monotonic()-start,
                     "stdout":proc.stdout.decode(errors="replace"),"stderr":proc.stderr.decode(errors="replace"),"pass":success})
        save()
        if not success: raise AssertionError((label,proc.returncode,proc.stderr[:500]))
        return proc
    def write(name,data): (work/name).write_text(data);return name
    def native(label,source,groups=GROUPS,objects=OBJS,exit=0,diag=None):
        dst="out/"+label
        run(label,[compiler,"native-build",source,"-o",dst,*groups,*objects],exit=exit,diag=diag)
        assert (work/dst).exists()==(exit==0)
        return dst
    run("compile-buffer",[zig,"cc","-O2","-c","buffer.c","-o","objects/buffer.o"])
    run("compile-file",[zig,"cc","-O2","-c","file.c","-o","objects/file.o"])
    run("archive-file",[zig,"ar","rcs","objects/file.a","objects/file.o"])
    normal=native("normal","main.yv")
    run("run-normal",[normal],stdout=b"native resource heap and file: passed\n",stderr=NORMAL)
    low=native("lowfd","lowfd.yv")
    proc=run("run-six-fd",[low],stdout=b"resource low fd: passed\n",limit=6)
    lines=proc.stderr.decode().splitlines()
    assert lines.count("F:drop:1:2")==65 and lines.count("F:drop:2:1")==64 and lines.count("F:drop:1:1")==64
    assert len(lines)==451
    # Ordinary checking never grants a group, and transform and resource grants
    # cannot substitute for each other or collide on an emitted C name.
    run("ordinary-check-unbound",[compiler,"check","main.yv"],exit=1,diag="U0001")
    native("transform-does-not-grant","main.yv",["--bind","yavo_native_buffer"],exit=1,diag="U0001")
    native("group-conflict","main.yv",GROUPS+["--bind","yavo_native_file_open"],exit=2,diag="overlapping")
    native("duplicate-group","main.yv",GROUPS+["--resource","yavo_native_buffer"],exit=2,diag="duplicate")
    native("bad-group","main.yv",["--resource","@yavo_native_buffer"],exit=2)
    native("missing-group","main.yv",["--resource","yavo_native_buffer"],exit=1,diag="U0001")
    for label, body, expected in (
        ("forge","fn main() { let _ = native.Resource{} }","E0001"),
        ("parameterized","fn f(_h: native.Resource[int]) {}\nfn main() {}","E0001"),
        ("clone","fn f(h: native.Resource) { let _ = h.clone() }\nfn main() {}","U0001"),
        ("eq","fn f(h: native.Resource) -> bool { return h == h }\nfn main() {}","E0501"),
        ("copy-bound","fn dup[T: Copy](h:T)->T { return h }\nfn f(h: sink native.Resource) { let _ = dup(h) }\nfn main() {}","E0001"),
        ("nested-copy","fn dup[T: Copy](h:T)->T { return h }\nfn f(h: sink ?native.Resource) { let _ = dup(h) }\nfn main() {}","E0001"),
        ("dynamic-erasure","interface Q { fn value(self)->int }\nstruct Owner: Q { r: native.Resource\nfn value(self)->int { return 1 } }\nfn f(h:sink native.Resource) { let _owner: Box[Q] = Box(Owner{r:h}) }\nfn main() {}","E0001"),
        ("shared-clone","fn f(h: Rc[Heap[native.Resource]]) { let _ = h.clone() }\nfn main() {}","E0001"),
        ("heap-capture","fn ok(_d: native.Resource) -> bool { return true }\nfn f(d: sink native.Resource) { let _ = Heap[int].by((a,b) => ok(d) && a < b) }\nfn main() {}","E0001"),
        ("send","fn receive(_r: sink native.Resource) {}\nfn f(h: sink native.Resource) { scope { let _t = spawn receive(h) } }\nfn main() {}","E0701"),
        ("sync","fn receive(_r: native.Resource) {}\nfn f(h: sink native.Resource) { scope { let _t = spawn receive(h) } }\nfn main() {}","E0702"),
        ("native-field","fn f(h: native.Resource) { let _ = h.state }\nfn main() {}","U0001"),
    ):
        src=write(label+".yv","use std/{native, collections}\n"+body+"\n")
        run(label,[compiler,"check",src],exit=1,diag=expected)
    for label, body, expected in (
        ("read-only","fn f(r: native.Resource, input: []byte, out: inout Vec[byte]) { let _ = native.applyResource(\"yavo_native_buffer\", &r, input, &out, 8) catch _ { return } }","E0014"),
        ("input-output-alias","fn f(r: inout native.Resource, b: inout Vec[byte]) { let _ = native.applyResource(\"yavo_native_buffer\", &r, b, &b, 8) catch _ { return } }","E0102"),
        ("active-resource","fn inspect(_r: &native.Resource) {}\nfn f(r: inout native.Resource, b: []byte, out: inout Vec[byte]) { let view: &native.Resource = &r\nlet _ = native.applyResource(\"yavo_native_buffer\", &r, b, &out, 8) catch _ { return }\ninspect(view) }","E0102"),
        ("active-slot","fn inspect(_r: &?native.Resource) {}\nfn f(slot: inout ?native.Resource, b: []byte) { let view: &?native.Resource = &slot\nnative.openResource(\"yavo_native_buffer\", b, &slot) catch _ { return }\ninspect(view) }","E0102"),
        ("moved","fn f(r: sink native.Resource, input: []byte, out: inout Vec[byte]) { var owner = r\nvar moved = owner\nlet _ = native.applyResource(\"yavo_native_buffer\", &owner, input, &out, 8) catch _ { return } }","E0402"),
        ("dynamic-group","fn f(group: str, slot: inout ?native.Resource, input: []byte) { native.openResource(group, input, &slot) catch _ { return } }","E0001"),
        ("wrong-slot","fn f(slot: inout int, input: []byte) { native.openResource(\"yavo_native_buffer\", input, &slot) catch _ { return } }","E0001"),
    ):
        src=write(label+".yv","use std/native\n"+body+"\nfn main() {}\n")
        native(label,src,exit=1,diag=expected)
    fields=write("fields.yv", "use std/native\nuse api\nstruct Slot { value: ?native.Resource }\nstruct Holder { value: native.Resource }\nfn main() { var slot = Slot{value: none}\nlet seed: Vec[byte]=[5]\napi.openBuffer(seed,&slot.value) catch _ { panic(\"open\") }\nif let owner=take(&slot.value) { var holder=Holder{value:owner}\nvar out: Vec[byte]=[]\nlet n=api.buffer(seed,&holder.value,&out,1) catch _ { panic(\"apply\") }\nassert(n==1 && out[0]==10)\nprintln(\"field ownership passed\")\nreturn }\npanic(\"missing owner\") }\n")
    field_bin=native("fields",fields)
    run("field-run",[field_bin],stdout=b"field ownership passed\n",stderr=b"B:opened:5\nB:drop:5\n")
    # Literal, explicit authority, module qualification are not filename based.
    write("native.yv","pub struct Resource { value: int }\npub fn openResource(x: int) -> int { return x+1 }\n")
    local=write("shadow.yv","use native\nfn main() { let x = native.Resource{value: 41}\nassert(native.openResource(x.value)==42)\nprintln(42) }\n")
    run("user-module-shadow",[compiler,"build",local,"--release","-o","out/shadow"])
    run("user-shadow-run",["out/shadow"],stdout=b"42\n",stderr=b"")
    # Wrong/missing object link fails before publication; normal paths unchanged.
    native("wrong-library","main.yv",GROUPS,["--object","objects/buffer.o"],exit=4)
    native("missing-object","main.yv",GROUPS,["--object","objects/missing.o"],exit=3)
    sentinel=work/"out/sentinel";sentinel.write_bytes(b"existing")
    run("no-overwrite",[compiler,"native-build","main.yv","-o","out/sentinel",*GROUPS,*OBJS],exit=3,diag="cannot publish")
    assert sentinel.read_bytes()==b"existing"
    report.update(passed=True,normal_drop_order=True,emfile_cycles=64,close_counts={"full":65,"partial_explicit":64,"emfile_partial":64})
    save()
    print(json.dumps({"passed":True,"commands":len(rows),"emfile_cycles":64},sort_keys=True))
if __name__=="__main__":main()

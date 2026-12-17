#!/usr/bin/env python3
"""Measure real Box allocator entries with old/new embedded std/http, on loopback."""
import argparse
import hashlib
import json
import select
import socket
import subprocess as sp
from pathlib import Path

a = argparse.ArgumentParser(description=__doc__)
a.add_argument('before', type=Path)
a.add_argument('after', type=Path)
a.add_argument('--out', type=Path, required=True)
args = a.parse_args()
out = args.out.resolve(strict=True)
base = """use std/{http, io}
fn exercise() -> () ! HttpError {
    var l = try http.listen()
    let port = try http.port(l)
    io.writeAll(format("${port}\\n")) catch _ { panic("control pipe") }
    var c = try http.accept(l, 3000)
    assert(c.target == "/heap" && c.method == "GET" && c.body == "")
    try http.respond(&c, 200, "{}", 3000)
    try http.closeListener(&l)
}
fn main() { exercise() catch _ { panic("exchange") } }
"""
root = Path('compiler/runtime')
h = root / 'yavo_rt.h'
old = base
for new, legacy in dict(listen='listenOwned',port='listenerPort',accept='acceptGetOwned',respond='respondOwned').items():
    old = old.replace('http.'+new+'(', 'http.'+legacy+'(')
instrumented = out / 'include'
instrumented.mkdir(exist_ok=True)
for p in root.glob('*.h'):
    if p != h:
        (instrumented / p.name).write_bytes(p.read_bytes())
text = h.read_text()
point = 'static void *yv_box_alloc(size_t size, uint32_t line, uint32_t col) {'
assert text.count(point) == 1
text = text.replace(point, point+'\n    (void)fputs("D26 BOX_ALLOC\\n", stderr);')
(instrumented / h.name).write_text(text)

def digest(data):
    return hashlib.sha256(data).hexdigest()

examples={}
for side, compiler, source, target in [('before',args.before,old,2),('after',args.after,base,0)]:
    compiler = compiler.resolve(strict=True)
    yv,c,bin = [out / f'boxes-{side}{ext}' for ext in ('.yv','.c','')]
    yv.write_text(source)
    sp.run([compiler,'emit-c',yv,'-o',c],check=True,timeout=30)
    emitted=c.read_text().count('yv_box_alloc(')
    assert emitted == target, (side, emitted)
    sp.run(['cc','-std=c17','-O2','-DYV_ALLOC_CHECK','-fno-strict-aliasing',
            '-I',instrumented,c,'-pthread','-lm','-o',bin],check=True,timeout=40)
    examples[side]={'executable':digest(bin.read_bytes()),'compiler':digest(compiler.read_bytes()),
                    'source':digest(yv.read_bytes()),'c':digest(c.read_bytes()),
                    'generated_box_sites':emitted,'observed_counts':[], 'wire_sha256':[]}
    for i in range(16):
        with sp.Popen([bin],stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.PIPE) as p:
            try:
                assert select.select([p.stdout],[],[],4)[0], 'timed out reading port'
                port=int(p.stdout.readline())
                with socket.create_connection(('127.0.0.1',port),timeout=4) as s:
                    s.sendall(b'GET /heap HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n')
                    s.shutdown(socket.SHUT_WR)
                    chunks=[]
                    while (b:=s.recv(4096)):
                        chunks.append(b)
                    data=b''.join(chunks)
                more,err=p.communicate(timeout=4)
                assert p.returncode==0 and more==b'' and err==b'D26 BOX_ALLOC\n'*target, (p.returncode,err)
                assert data==b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n{}', data
                examples[side]['observed_counts'].append(err.count(b'D26 BOX_ALLOC\n'))
                examples[side]['wire_sha256'].append(digest(data))
            finally:
                if p.poll() is None:
                    p.kill()
print(json.dumps(examples,indent=2))

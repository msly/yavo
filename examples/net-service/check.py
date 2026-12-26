#!/usr/bin/env python3
"""Independent, loopback-only Linux client. The server is an already built Yavo binary."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import resource
import select
import socket
import statistics
import struct
import subprocess
import sys
import time

def emit(**fields):
    print(json.dumps(fields, sort_keys=True), flush=True)

def wait_for(test, what, seconds=4):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return
        time.sleep(.005)
    raise AssertionError(what)

def sockets(p):
    found = 0
    for f in (Path('/proc')/str(p.pid)/'fd').iterdir():
        try:
            found += os.readlink(f).startswith('socket:[')
        except FileNotFoundError:
            pass
    return found

def status(p):
    rows = (Path('/proc')/str(p.pid)/'status').read_text().splitlines()
    return {k:int(v.strip().split()[0]) for k,v in (r.split(':',1) for r in rows)
            if k in ('Threads', 'VmHWM')}

@contextmanager
def server(exe, workers, waiting, ms, after, nofile=None):
    def limits():
        _, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        resource.setrlimit(resource.RLIMIT_NOFILE, (nofile, hard))
    p = subprocess.Popen([str(exe), *map(str, (workers, waiting, ms, after))],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, preexec_fn=limits if nofile else None)
    try:
        assert select.select([p.stdout], [], [], 8)[0], 'missing ready line'
        line = p.stdout.readline()
        assert line.startswith(b'port='), (line, p.stderr.read() if p.poll() is not None else b'')
        port = int(line.split(b'=')[1]); assert 1 <= port <= 65535
        wait_for(lambda: status(p)['Threads'] == workers + 1, 'worker count')
        assert sockets(p) == 1
        yield p, ('127.0.0.1', port)
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=5)
        p.stdout.close(); p.stderr.close()

def connect(addr):
    return socket.create_connection(addr, timeout=5)

def reply(c, data):
    c.sendall(data)
    r = bytearray()
    while len(r) < 2:
        b = c.recv(2-len(r))
        assert b, ('early EOF', r)
        r.extend(b)
    assert bytes(r) == sum(data).to_bytes(2, 'big')
    assert c.recv(1) == b''
    return bytes(r)

def one(addr, data):
    with connect(addr) as c:
        return reply(c, data)

def finish(p, **expected):
    out, err = p.communicate(timeout=10)
    assert p.returncode == 0 and err == b'', (p.returncode, out, err)
    got = dict((k,int(v)) for k,v in (w.split('=') for w in out.decode().split()))
    assert all(got[k] == v for k,v in expected.items()), (got,expected)
    assert got['active'] == 0, got
    return got

def checks(exe):
    # First 2 stay busy, third waits in the channel, fourth is held by send,
    # fifth stays in the OS backlog. No sleeps used in place of observability.
    with server(exe, 2, 1, 20000, 1, 24) as (p,a), ExitStack() as st:
        clients = [st.enter_context(connect(a)) for _ in range(5)]
        wait_for(lambda: sockets(p) == 5, 'listener + 2 workers + 1 buffered + 1 sender')
        assert status(p)['Threads'] == 3
        reply(clients[0], b'\x00\xff')  # first completion requests graceful stop
        assert clients[3].recv(1) == b''  # blocked sender woke and dropped its owner
        reply(clients[1], b'\xf3\x1a')
        reply(clients[2], b'\x0b\x64')  # queued BEFORE closure; must drain
        got = finish(p, finished=3, high=2, ok=3)
        try:
            assert clients[4].recv(1) == b''
        except ConnectionResetError:
            pass
        emit(case='saturation-stop-drain', server_socket_fds=5, threads=3, result=got)

    with server(exe, 1, 1, 180, 5, 24) as (p,a):
        with connect(a) as c:
            c.shutdown(socket.SHUT_WR); assert c.recv(1) == b''
        with connect(a) as c:
            c.sendall(b'\x01'); c.shutdown(socket.SHUT_WR); assert c.recv(1) == b''
        with connect(a) as c:
            c.sendall(b'\xff'); assert c.recv(1) == b''  # no FIN; stuck peer times out
        with connect(a) as c:
            c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii',1,0))
        one(a,b'\xfa\xff')  # next job after failures must still work
        emit(case='empty-partial-idle-reset-recovery', result=finish(p, finished=5, ok=1, short=2, timeout=1, io=1, high=1))

    with server(exe, 2, 3, 1000, 300, 24) as (p,a):
        samples=[]
        for i in range(300):
            one(a,bytes([i%256,(i*7)%256]))
            if i in (31,127,255):
                wait_for(lambda: sockets(p)==1,'FD recovery')
                samples.append([i+1,sockets(p),status(p)['Threads']])
        emit(case='300-under-RLIMIT_NOFILE-24', idle_samples=samples, result=finish(p,finished=300,ok=300))

    # Real OS EMFILE, not an invalid token: the accept owner must not turn
    # that error into a success, and pending workers must not hang on join.
    with server(exe,1,128,5000,1000,24) as (p,a), ExitStack() as st:
        clients = [st.enter_context(connect(a)) for _ in range(25)]
        wait_for(lambda: sockets(p) == 21, '24 FDs: standard 3 + listener + 20 streams')
        for c in clients:
            try: c.shutdown(socket.SHUT_WR)
            except OSError: pass
        out,err=p.communicate(timeout=8)
        assert (p.returncode,out,err)==(1,b'',b'accept io 24\n'),(p.returncode,out,err)
        emit(case='real-EMFILE', rlimit=24, exit=p.returncode, stderr=err.decode().strip())

def rejects(compiler):
    # Check the original failing operation, not just a nonzero status.
    # Before the shared claim/owned path the old Sync primary was
    # std/netserve.yv:117:58; keep checking the same spawn argument.
    here=Path(__file__).resolve().parent
    cases={'reject_forge.yv':('reject_forge.yv',2,24,'E0010'),
           'reject_consume.yv':('reject_consume.yv',5,33,'E0401'),
           'reject_handler_sync.yv':('std/netserve.yv',124,58,'E0702'),
           'reject_owned_moved.yv':('reject_owned_moved.yv',12,22,'E0402'),
           'reject_owned_borrow.yv':('reject_owned_borrow.yv',8,33,'E0401'),
           'reject_owned_sync.yv':('std/netserve.yv',161,58,'E0702')}
    for filename,(primary,line,column,code) in cases.items():
        t=subprocess.run([compiler,'check',filename],cwd=here,capture_output=True,timeout=15)
        prefix=f'{primary}:{line}:{column}: {code}:'
        assert t.returncode==1 and t.stdout==b'' and t.stderr.decode().splitlines()[0].startswith(prefix),(filename,t)
        emit(case=filename, exit=t.returncode, primary=prefix)

def timing(exe,pairs,n):
    payload=[bytes((i%256,(i*37+5)%256)) for i in range(n)]
    truth=hashlib.sha256(b''.join(sum(d).to_bytes(2,'big') for d in payload)).hexdigest()
    times={1:[],4:[]}; rss={1:[],4:[]}
    def timed(w,rep):
        with server(exe,w,4,10000,n+17) as (p,a), ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _:one(a,b'xy'),range(16)))
            begin=time.perf_counter_ns()
            actual=list(pool.map(lambda d:one(a,d),payload))
            elapsed=time.perf_counter_ns()-begin
            assert hashlib.sha256(b''.join(actual)).hexdigest()==truth
            st=status(p); assert st['Threads']==1+w
            one(a,b'ab')
            f=finish(p,finished=n+17,ok=n+17)
            emit(case='timing',pair=rep,workers=w,queue=4,clients=8,jobs=n,elapsed_ns=elapsed,
                 server_peak_rss_kib=st['VmHWM'],observed_handler_high=f['high'],sha256=truth)
            times[w].append(elapsed/1e6); rss[w].append(st['VmHWM'])
    for rep in range(pairs):
        for w in ((1,4) if rep%2==0 else (4,1)): timed(w,rep+1)
    for w,rows in times.items():
        med=statistics.median(rows)
        emit(case='summary',workers=w,pairs=pairs,milliseconds_median=med,
             milliseconds_MAD=statistics.median(abs(i-med) for i in rows),
             milliseconds_range=[min(rows),max(rows)],requests_per_second_at_median=n*1000/med,
             peak_rss_kib_range=[min(rss[w]),max(rss[w])])
    delta=[(b/a-1)*100 for a,b in zip(times[1],times[4])]
    emit(case='paired-w4-vs-w1', percent_median=statistics.median(delta),percent_range=[min(delta),max(delta)])

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('server',type=Path)
    ap.add_argument('--timing',action='store_true')
    ap.add_argument('--diagnostics',type=Path,help='also check three source rejections with this Yavo compiler')
    ap.add_argument('--pairs',type=int,default=8)
    ap.add_argument('--jobs',type=int,default=384)
    args=ap.parse_args()
    if not __debug__: ap.error('Python assertions must be enabled')
    if not (sys.platform=='linux' and 1<=args.pairs<=30 and 32<=args.jobs<=4096):
        ap.error('Linux /proc, pairs 1..30, jobs 32..4096 required')
    if args.diagnostics: rejects(args.diagnostics.resolve(strict=True))
    if args.timing: timing(args.server.resolve(strict=True),args.pairs,args.jobs)
    else: checks(args.server.resolve(strict=True))

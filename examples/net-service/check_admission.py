#!/usr/bin/env python3
"""Loopback-only admission and dispatch policy witness (Linux /proc FD counts)."""
import argparse, json, os, resource, select, socket, subprocess, sys, time
from pathlib import Path

def wait_for(predicate, seconds=2.0):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        got=predicate()
        if got: return got
        time.sleep(.005)
    raise AssertionError("bounded condition timed out")

def read(s, expected, seconds=2.0):
    s.settimeout(seconds)
    got=s.recv(1)
    assert got==expected, (got,expected)
    return got

def eof(s, seconds=2.0):
    try: read(s,b"",seconds)
    except ConnectionResetError: pass

class Run:
    def __init__(self, exe, mode, limit):
        def limits():
            _, hard=resource.getrlimit(resource.RLIMIT_NOFILE)
            resource.setrlimit(resource.RLIMIT_NOFILE,(limit,hard))
        self.p=subprocess.Popen([exe,mode],stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.DEVNULL,
                                preexec_fn=limits)
        self.clients=[]
        assert select.select([self.p.stdout],[],[],3)[0], "listener startup timed out"
        line=self.p.stdout.readline()
        assert line.startswith(b"port="),line
        self.port=int(line.split(b"=")[1])
        self.base=wait_for(lambda: self.fd() if self.fd()>=4 else 0)
        self.limit=limit
    def fd(self):
        return len(os.listdir(f"/proc/{self.p.pid}/fd"))
    def dial(self):
        s=socket.create_connection(("127.0.0.1",self.port),timeout=2)
        self.clients.append(s); return s
    def active(self):
        s=self.dial();read(s,b"A");return s
    def fill(self):
        active=[self.active() for _ in range(2)]
        queued=[self.dial() for _ in range(4)]
        wait_for(lambda:self.fd()==self.base+6)
        return active,queued
    def finish(self, expected):
        out,err=self.p.communicate(timeout=8)
        assert self.p.returncode==expected,(self.p.returncode,out,err)
        return {"exit":self.p.returncode,"stdout":out.decode(),"stderr":err.decode()}
    def dispose(self):
        for s in self.clients: s.close()
        if self.p.poll() is None:
            self.p.terminate()
            try:self.p.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                self.p.kill();self.p.communicate()

def release(s):
    s.sendall(b"C");eof(s)

def good(exe):
    r=Run(exe,"reject",24)
    try:
        active,queue=r.fill()
        full=r.fd()
        start=time.monotonic()
        overflow=r.dial()
        eof(overflow,1)
        overflow_ms=round((time.monotonic()-start)*1000,2)
        wait_for(lambda:r.fd()==full)
        time.sleep(.65)
        # Expiry is not a timer closing queued sockets: all four are still held.
        ready=select.select(queue,[],[],.05)[0]
        assert not ready, "queued connection was closed before being dequeued"
        assert r.fd()==full
        retained_after_expiry=r.fd()
        for s in active:release(s)
        for s in queue:eof(s)
        wait_for(lambda:r.fd()==r.base)
        new=r.active();new.sendall(b"S");eof(new)
        res=r.finish(0);assert res["stdout"]=="stopped\n" and not res["stderr"]
        return dict(case="reject-overflow-expire-at-dispatch-recover",limit=24,base=r.base,
                    full=full,retained_after_expiry=retained_after_expiry,overflow_eof_ms=overflow_ms,**res)
    finally:r.dispose()

def legacy(exe):
    r=Run(exe,"legacy",24)
    try:
        active,queue=r.fill()
        held=r.dial()
        wait_for(lambda:r.fd()==r.base+7)
        time.sleep(.65)
        assert not select.select(queue+[held],[],[],.05)[0]
        held_count=r.fd()
        for s in active:release(s)
        for s in queue+[held]:
            read(s,b"A");release(s)
        wait_for(lambda:r.fd()==r.base)
        new=r.active();new.sendall(b"S");eof(new)
        res=r.finish(0);assert res["stdout"]=="stopped\n" and not res["stderr"]
        return dict(case="legacy-blocking-send-drain",limit=24,base=r.base,held=held_count,**res)
    finally:r.dispose()

def stop_saturated(exe):
    r=Run(exe,"reject",24)
    try:
        active,queue=r.fill()
        time.sleep(.65)
        assert r.fd()==r.base+6
        active[0].sendall(b"S");eof(active[0])
        release(active[1])
        for s in queue:eof(s)
        res=r.finish(0)
        assert res["stdout"]=="stopped\n" and not res["stderr"]
        return dict(case="stop-saturated-expired-queue",limit=24,base=r.base,**res)
    finally:r.dispose()

def exhausted(exe):
    r=Run(exe,"reject",10)
    try:
        active,queue=r.fill()
        assert r.fd()==10
        time.sleep(.65)
        extra=r.dial() # no descriptor capacity; real accept must fail
        # Allow accept loop to observe the pending connection and stop.
        time.sleep(.1)
        for s in active:release(s)
        for s in queue:eof(s)
        res=r.finish(1);assert res["stderr"]=="accept io 24\n",res
        # A new server under the same low limit is still usable with one stream.
        r2=Run(exe,"reject",10)
        try:
            s=r2.active();s.sendall(b"S");eof(s);next_res=r2.finish(0)
            assert next_res["stdout"]=="stopped\n" and not next_res["stderr"]
        finally:r2.dispose()
        return dict(case="accept-emfile-explicit-stop-clean-restart",limit=10,base=r.base,full=10,recovery=next_res,**res)
    finally:r.dispose()

def main():
    p=argparse.ArgumentParser();p.add_argument("exe",type=Path);p.add_argument("--rounds",type=int,default=1)
    args=p.parse_args()
    if not __debug__ or sys.platform != 'linux' or not 1<=args.rounds<=5:
        p.error('requires Linux /proc, assertions enabled, and 1..5 rounds')
    exe=str(args.exe.resolve(strict=True))
    rows=[]
    for i in range(args.rounds):
        for test in (legacy,good,stop_saturated,exhausted):rows.append(dict(round=i,**test(exe)))
    print(json.dumps(rows,indent=2))

if __name__=="__main__":main()

#!/usr/bin/env python3
"""Linux independent loopback witness: stop ownership, queue and active lifetime."""
import argparse
import contextlib
import errno
import hashlib
import json
from pathlib import Path
import resource
import select
import socket
import subprocess
import time

HOST = "127.0.0.1"
TIMEOUT = 5
cases, metrics = [], {}


def fd_count(p):
    return len(list(Path(f"/proc/{p.pid}/fd").iterdir()))


def wait_fd(p, count, seconds=1.2):
    end = time.monotonic() + seconds
    while True:
        assert p.poll() is None, p.returncode
        actual = fd_count(p)
        if actual == count:
            return actual
        assert time.monotonic() < end, (count, actual)
        time.sleep(.01)


def receive(s, expected):
    got = b""
    while len(got) < len(expected):
        chunk = s.recv(len(expected) - len(got))
        assert chunk, (got, expected)
        got += chunk
    assert got == expected, (got, expected)


def closed(s):
    try:
        assert s.recv(1) == b"", "unexpected handler response after stop"
    except ConnectionResetError:
        pass


def connect(port):
    s = socket.create_connection((HOST, port), timeout=TIMEOUT)
    s.settimeout(TIMEOUT)
    return s


def connect_status(port):
    with socket.socket() as s:
        s.settimeout(.3)
        return s.connect_ex((HOST, port))


@contextlib.contextmanager
def running(exe, mode, limit):
    def limits():
        _, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        resource.setrlimit(resource.RLIMIT_NOFILE, (min(limit, hard) if hard != resource.RLIM_INFINITY else limit, hard))
    with subprocess.Popen([exe, mode], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          preexec_fn=limits) as p:
        try:
            assert select.select([p.stdout], [], [], TIMEOUT)[0], "startup missing"
            line = p.stdout.readline()
            assert line.startswith(b"port="), line
            port = int(line[5:])
            yield p, port
        finally:
            if p.poll() is None:
                p.kill()
                p.communicate(timeout=TIMEOUT)


def finish(p, wanted):
    out, err = p.communicate(timeout=TIMEOUT)
    assert p.returncode == wanted, (p.returncode, out, err)
    if wanted == 0:
        assert out == b"stopped\n" and not err, (out, err)
    else:
        assert out == b"" and err == b"accept io 24\n", (out, err)
    return {"exit":p.returncode,"stdout":out.decode(),"stderr":err.decode()}


def cycle(exe, mode, baseline, *, limit=10, timeout_exit=False):
    with running(exe, mode, limit) as (p, port), contextlib.ExitStack() as stack:
        initial = wait_fd(p, 4)
        active = stack.enter_context(connect(port)); receive(active, b"A")
        first = stack.enter_context(connect(port))
        second = stack.enter_context(connect(port))
        wait_fd(p, 7)
        extra = stack.enter_context(connect(port))
        if mode == "legacy":
            full = wait_fd(p, 8)
        else:
            closed(extra);full = wait_fd(p, 7)
        active.sendall(b"S"); receive(active, b"S")
        # Both cases share the exact same handler with its original finite
        # read budget; only ownership of listener and queue policy differs.
        if baseline:
            after_stop = wait_fd(p, 7)
            assert connect_status(port) == 0, "baseline listener no longer in backlog"
            for queued in (first, second):
                assert not select.select([queued], [], [], .04)[0], "baseline queue drained too early"
            if mode == "legacy": closed(extra)
            active.sendall(b"D"); receive(active,b"D"); closed(active)
            # Legacy borrowed serve deliberately drains already admitted work.
            for queued in (first,second):
                receive(queued,b"A");queued.sendall(b"X");closed(queued)
            end = finish(p,0)
            metrics[mode]={"initial":initial,"full":full,"stopped_while_active":after_stop,
                           "new_connect_succeeded":True,"queued_handlers_invoked":2,"final":end}
        else:
            # Listener and all unstarted queue/producer owners are gone
            # before any signal lets the active handler return.
            start=time.monotonic()
            after_stop=wait_fd(p,4)
            refused=connect_status(port)
            assert refused==errno.ECONNREFUSED, refused
            for queued in (first, second, extra): closed(queued)
            assert p.poll() is None and not select.select([active],[],[],.04)[0]
            if not timeout_exit:
                active.sendall(b"D"); receive(active,b"D");closed(active)
            else:
                closed(active)  # original active timeout, no forced kill
            end=finish(p,0)
            metrics[mode+("-timeout" if timeout_exit else "")+(f"-fd{limit}" if limit!=10 and not timeout_exit else "")]={
                "initial":initial,"full":full,"stopped_while_active":after_stop,
                "new_connect_errno":refused,"queued_handler_responses":0,
                "active_handshake_ended_by":"original timeout" if timeout_exit else "explicit last byte",
                "observed_stop_to_exit_ms":(time.monotonic()-start)*1000,"limit":limit,"final":end}
        cases.append(("old borrowed" if baseline else "owned")+" "+mode+(" active timeout" if timeout_exit else "")+(f" FD {limit}" if limit!=10 else ""))


def accept_failure(exe):
    with running(exe,"legacy",5) as (p,port),contextlib.ExitStack() as stack:
        wait_fd(p,4)
        active=stack.enter_context(connect(port));receive(active,b"A")
        wait_fd(p,5)
        # No spare descriptor for another accept. The listener must close
        # while the already active handler remains alive.
        extra=stack.enter_context(connect(port))
        wait_fd(p,4)
        assert connect_status(port)==errno.ECONNREFUSED
        closed(extra)
        assert not select.select([active],[],[],.04)[0]
        active.sendall(b"X");closed(active)
        metrics["accept_failure"]={"limit":5,"while_active":4,"final":finish(p,1)}
    cases.append("owned accept EMFILE preserves error, closes before active join")


def main(exe, baseline):
    identity=hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    cycle(exe,"legacy",baseline)
    cycle(exe,"reject",baseline)
    if not baseline:
        cycle(exe,"legacy",False,limit=8,timeout_exit=True)
        accept_failure(exe)
        # A fresh same-executable process at low FD can still operate.
        cycle(exe,"reject",False,limit=8)
    assert hashlib.sha256(Path(exe).read_bytes()).hexdigest()==identity
    print(json.dumps({"status":"passed","checks":len(cases),"cases":cases,
                      "metrics":metrics,"binary_sha256":identity},sort_keys=True))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("executable",type=Path)
    p.add_argument("--baseline",action="store_true")
    a=p.parse_args()
    try:main(str(a.executable.resolve(strict=True)),a.baseline)
    except BaseException:
        print(json.dumps({"status":"failed","checks":len(cases),"cases":cases,"metrics":metrics},sort_keys=True))
        raise

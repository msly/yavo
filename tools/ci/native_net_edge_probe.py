#!/usr/bin/env python3
"""Diagnostic-only actual macOS comparison. No system setting change, arbitrary
host lookup, third-party connection or fallback. A contract mismatch is failure."""
import argparse
import errno
import hashlib
import json
from pathlib import Path
import platform
import socket
import subprocess
import time

ROOT=Path(__file__).resolve().parents[2]
SIZES=(0,128,8192,9216,9217,65507,65508)
NUMBERS=('127.0.0.1','0:0:0:0:0:0:0:1','127.1','2130706433','0x7F.1','0177.0.0.1','[::1]','fe80::1%lo','not::ipv6')
VALID={'127.0.0.1':'127.0.0.1','0:0:0:0:0:0:0:1':'::1'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def datagram(size):
    payload=bytes(i%251 for i in range(size))
    recovery=b'\x00\xff*'
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sender, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as receiver:
        sender.bind(('127.0.0.1',0))
        receiver.bind(('127.0.0.1',0))
        receiver.settimeout(1)
        try:
            sent=sender.sendto(payload,receiver.getsockname())
        except OSError as error:
            failed=dict(stage='send',status='Io',errno=error.errno)
            receiver.settimeout(0.05)
            try:
                data,source=receiver.recvfrom(65536)
                failed['after_error']={'unexpected':len(data),'source':source}
            except socket.timeout:
                failed['after_error']='Timeout'
            receiver.settimeout(1)
            n=sender.sendto(recovery,receiver.getsockname())
            data,source=receiver.recvfrom(65536)
            failed['recovery']=n==len(recovery) and data==recovery and source==sender.getsockname()
            return failed
        data,source=receiver.recvfrom(65536)
        return dict(status='OK',stage='send-receive',sent=sent,received=len(data),
                    exact=data==payload and source==sender.getsockname())


def numeric_native(text):
    family=socket.AF_INET6 if ':' in text else socket.AF_INET
    try:parsed=socket.inet_ntop(family,socket.inet_pton(family,text))
    except OSError as e:parsed={'status':'rejected','errno':e.errno}
    # These are fixed numeric/legacy-numeric strings only. AI_NUMERICHOST is
    # a mandatory native check, never an OS resolver search or hostname DNS.
    try:
        addresses=socket.getaddrinfo(text,None,family,socket.SOCK_STREAM,0,socket.AI_NUMERICHOST)
        numeric=sorted(set(a[4][0] for a in addresses))
    except socket.gaierror as e:numeric={'status':'rejected','errno':e.errno}
    return dict(inet_pton=parsed,ai_numerichost=numeric)


def execute(argv,timeout=20):
    begin=time.monotonic()
    q=subprocess.run([str(x) for x in argv],stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout)
    return dict(argv=[str(x) for x in argv],exit_code=q.returncode,
                stdout=q.stdout.decode('utf-8','replace'),stderr=q.stderr.decode('utf-8','replace'),
                elapsed_ms=round((time.monotonic()-begin)*1000),stdout_sha256=sha(q.stdout),stderr_sha256=sha(q.stderr))


def main(compiler,output):
    assert platform.system()=='Darwin' and platform.machine() in ('arm64','aarch64'), 'wrong native runner'
    output.mkdir(parents=True)
    source=ROOT/'tools/ci/native_net_edge_probe.yv'
    exe=output/'probe'
    build=execute([compiler,'build',source,'--release','-o',exe],600)
    report=dict(host=platform.platform(),machine=platform.machine(),scope='only independent own IPv4 UDP sockets and numeric/legacy resolver spellings; no DNS external requests or sysctl changes',
                compiler_sha256=sha(compiler.read_bytes()),source_sha256=sha(source.read_bytes()),build=build,udp=[],resolve=[])
    if build['exit_code']!=0:
        report['passed']=False
        (output/'receipt.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
        return 1
    for size in SIZES:
        native=datagram(size)
        actual=execute([exe,'udp',size])
        lines=actual['stdout'].splitlines()
        if size==65508:
            expected=['send InvalidArgument','after-send-error Timeout','recovery OK']
        elif native['status']=='OK' and native.get('exact') and native.get('sent')==native.get('received')==size:
            expected=[f'send OK {size}',f'receive OK {size}']
        elif native['status']=='Io' and native.get('errno')==errno.EMSGSIZE and native.get('after_error')=='Timeout' and native.get('recovery'):
            expected=[f"send Io {native['errno']}",'after-send-error Timeout','recovery OK']
        else:expected=None
        match=expected is not None and actual['exit_code']==0 and not actual['stderr'] and lines==expected
        report['udp'].append(dict(size=size,native=native,actual=actual,expected=expected,matched=match))
    for text in NUMBERS:
        # In the exact runtime, a native literal forces AI_NUMERICHOST. Non-
        # literals containing ':' or consisting entirely of decimal/hex
        # numeric labels are rejected by the existing pre-resolver checks.
        native=numeric_native(text)
        actual=execute([exe,'resolve',text])
        expected=['resolve OK 1',VALID[text]+' 0'] if text in VALID else ['resolve InvalidArgument']
        matched=actual['exit_code']==0 and not actual['stderr'] and actual['stdout'].splitlines()==expected
        report['resolve'].append(dict(text=text,native=native,actual=actual,expected=expected,matched=matched))
    report['passed']=all(x['matched'] for x in report['udp']+report['resolve'])
    (output/'receipt.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(json.dumps(report,sort_keys=True),flush=True)
    return 0 if report['passed'] else 1


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--compiler',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();raise SystemExit(main(a.compiler.resolve(strict=True),a.output.absolute()))

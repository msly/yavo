"""Bounded Linux end-to-end pipeline smoke, no implementation in Python."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('binary', type=Path)
    ap.add_argument('--scratch', type=Path, required=True)
    a=ap.parse_args()
    binary=a.binary.resolve(strict=True)
    raw=b'1970-01-01T00:59:59.999+01:00\n'
    expected=b'1969-12-31T23:59:59.999Z\n'
    records=200_000
    address_cap=16 << 20
    with tempfile.TemporaryDirectory(dir=a.scratch.resolve(),prefix='rfc3339-scale-') as d:
        output=Path(d)/'normalized'
        with output.open('wb') as dest, subprocess.Popen(
                ['prlimit',f'--as={address_cap}:{address_cap}','--',binary,'-'],
                stdin=subprocess.PIPE,stdout=dest,stderr=subprocess.PIPE) as p:
            batch=raw*1000
            for _ in range(records//1000):
                p.stdin.write(batch)
            p.stdin.close()
            p.stdin=None
            _,stderr=p.communicate(timeout=60)
        assert (p.returncode,stderr)==(0,b''),(p.returncode,stderr)
        actual=hashlib.sha256()
        with output.open('rb') as f:
            for chunk in iter(lambda:f.read(65536),b''):
                actual.update(chunk)
        oracle=hashlib.sha256()
        for _ in range(records//1000):
            oracle.update(expected*1000)
        assert output.stat().st_size==len(expected)*records and actual.digest()==oracle.digest()
    print(json.dumps(dict(records=records,input_bytes=len(raw)*records,output_bytes=len(expected)*records,
                          address_limit_bytes=address_cap,output_sha256=actual.hexdigest(),passed=True)))


if __name__=='__main__':
    main()

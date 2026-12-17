"""Compare the static order and operand aliasing of generated drop/free calls.
Usage: python3 drop_audit.py before.c after.c
This does not replace executing the same branches under an allocation checker.
"""
from hashlib import sha256
from pathlib import Path
import re, sys

def extract(path):
    ids = {}
    def norm(m):
        return m[1] + str(ids.setdefault(m[0], len(ids)))
    lines = [re.sub(r'\b([vtb])_\d+', norm, s)
             for s in Path(path).read_text().splitlines()
             if re.search(r'^(sh_[a-z_]*drop|yv_[a-z_]*drop|yv_vec_free)', s)]
    digest = sha256(('\n'.join(lines)+'\n').encode()).hexdigest()
    print(Path(path).name, 'calls', len(lines), 'operands', len(ids), 'normalized_sha256', digest)
    if not lines:
        raise SystemExit('no generated cleanup calls')
    return lines

if len(sys.argv) != 3 or extract(sys.argv[1]) != extract(sys.argv[2]):
    raise SystemExit('expected two matching generated cleanup call streams')
print('PASS: generated cleanup call order and operand reuse')

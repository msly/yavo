"""Fingerprint the original D30 fixtures and compare fresh receipts with the archived ones."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile


def digest(data):
    return sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        print(message, file=sys.stderr)
        raise SystemExit(2)


audit = Path(__file__).resolve().parents[2] / 'yv-d30-slice/audit/check.py'
archive, replay = map(Path, sys.argv[1:])
script_hash = digest(audit.read_bytes())
require(script_hash == '1791d4da8ae56cc9cea0a1598057f603b7ab6760e8e60703334507db73643fd7',
        'D30 audit source changed')
archive_hash = digest(archive.read_bytes())
require(archive_hash == '79c9d477f305bb46b7ba4767a7d5d678f42e5859a43436d8890c62f59cd0ef63',
        'not the original D30 evidence ZIP')
src = runpy.run_path(str(audit))
inputs = {}
for group in ('controls', 'calls'):
    for name, text, code in src[group]():
        item = dict(source=digest(text.encode()), expected=code)
        if group == 'calls':
            item['explicit'] = digest(text.replace('nextAdjacent(', 'nextAdjacent[int](', 1).encode())
        inputs[group + '/' + name] = item

receipts = {}
with ZipFile(archive) as z:
    require(z.testzip() is None, 'D30 archive failed CRC')
    for stem, status in [('audit-compiler', 0), ('audit', 1)]:
        fresh = (replay / (stem + '.json')).read_bytes()
        rc = int((replay / (stem + '.exit')).read_text())
        require(rc == status and fresh == z.read('results/' + stem + '.json'),
                stem + ': replay differs from D30')
        receipts[stem] = dict(exit=rc, sha256=digest(fresh))
        data = json.loads(fresh)
        for group, key in [('controls', 'before'), ('calls', 'old')]:
            rows = data['controls' if group == 'controls' else 'cases']
            expected = {n: code for n, _, code in src[group]()}
            require({n: r[key]['code'] for n, r in rows.items()} == expected, 'anchor drift: ' + group)

print(json.dumps(dict(archive=archive_hash, script=script_hash, maker=digest(src['MAKER'].encode()),
                      anchors={k: data[k] for k in ('base', 'old', 'new', 'original', 'generic')},
                      receipts=receipts, inputs=inputs), indent=2))
# A faithful replay still fails migration. Never translate regression or exit 2 into a pass.
sys.exit(receipts['audit']['exit'])

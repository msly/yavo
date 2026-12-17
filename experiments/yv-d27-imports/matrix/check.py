#!/usr/bin/env python3
"""Offline module-resolution matrix. Every entry goes through all four CLI modes."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ORIGIN = HERE.parents[1] / 'yv-d23-input' / 'compat'
SRC = {p: (HERE / (p + '.yv')).read_bytes() for p in ('other', 'peer')}
D23 = {k: (ORIGIN / k).read_bytes() for k in ('two-imports.yv', 'other.yv')}
assert sha256(D23['two-imports.yv']).hexdigest() == '68190e1612e8ed4b2959c5f34bdd28ac940f7ed1d38b3f52da231117bdf97229'
assert sha256(D23['other.yv']).hexdigest() == 'e6c8b84949fb8c720c2ab49c7ad4289734f904c33de69e0da5d10eb684436ef8'


def cases():
    original = D23['two-imports.yv'].decode()
    yield 'd23-offset', original.replace('r.offset', 'r.^offset'), 'E0010', "private field 'Input.offset'", ()
    yield 'd23-neutral', original.replace('r.offset', '0'), '', '0\n', ()
    # A ^ marks the expected primary byte, not a search for a word in stderr.
    for order in ('std-first', 'user-first'):
        def case(name, body, code='', expected='', aliases=(), modules=('std/input', 'other'), definitions=''):
            uses = modules if order == 'std-first' else tuple(reversed(modules))
            source = ''.join('use '+m+'\n' for m in uses) + '\n' + definitions
            source += 'fn main() {\n    '+body.replace('\n','\n    ')+'\n}\n'
            return name + '/' + order, source, code, expected, tuple(sorted(aliases))
        two = ('input.Input','other.Input')
        trio = ('std/input','other','peer')
        users = ('other','peer')
        c = case('minimal', 'let item: ^Input = other.stdin()\nprintln(item.n)', 'E0010', 'ambiguous', two)
        if order == 'std-first':
            assert c[1].replace('^', '').encode() == (HERE / 'collision.yv').read_bytes()
        yield c
        yield case('literal','let item = ^Input{n: 42}', 'E0010','ambiguous',two)
        yield case('three-way','let item: ^Input = peer.stdin()', 'E0010','ambiguous',two+('peer.Input',),trio)
        yield case('generic-arg','let x = other.identity[^Input](other.stdin())','E0010','ambiguous',two)
        yield case('generic-struct','let x: ^Carrier[int] = other.Carrier[int]{n: 11}', 'E0010','ambiguous',
                   ('other.Carrier','peer.Carrier'),users)
        yield case('qualified', 'let a: input.Input = input.stdin()\nlet b: other.Input = other.stdin()\n'
                   'let c = other.Input{n: 19}\nprintln(b.n + c.n)', expected='92\n')
        yield case('unique-short', 'let a: Carrier[other.Input] = other.Carrier[other.Input]{n: other.stdin()}\n'
                   'println(a.n.n)', expected='73\n')
        yield case('generic-qualified', 'let v = other.identity[peer.Input](peer.stdin())\n'
                   'let w = peer.identity[other.Input](other.stdin())\n'
                   'let x = other.Carrier[other.Input]{n: w}\nprintln(peer.reveal(v) + x.n.n)',
                   expected='94\n', modules=trio)
        yield case('module-lexical', 'let local: Input = stdin()\nlet remote = other.stdin()\n'
                   'let reader: input.Input = input.stdin()\nprintln(local.x + remote.n)',
                   expected='75\n',definitions='struct Input { x: int }\nfn stdin() -> Input { return Input{x: 2} }\n')
        yield case('binding-shadow','let v = other.stdin()\nlet other = v\nprintln(other.n)\n'
                   'let t: other.Input = other.Input{n: 23}\nprintln(t.n)',expected='73\n23\n')
        yield case('binding-no-fallback','let other = 42\nprintln(other.^stdin())', 'U0001','method')
        yield case('bare-function','let x = ^stdin()', 'E0010', "unknown function 'stdin'")
        yield case('bare-one-function','let x = ^stdin()', 'E0010', "unknown function 'stdin'", modules=('other',))
        yield case('private-std','let x = input.stdin()\nlet _ = x.^token','E0010',"private field 'Input.token'")
        yield case('forge-std','let _ = input.Input{^token: 4}', 'E0010', "private field 'Input.token'")
        yield case('private-user','let x = peer.stdin()\nlet _ = x.^n', 'E0010', "private field 'Input.n'", modules=users)
        yield case('private-generic', 'let x = peer.carry[other.Input](other.stdin())\nlet _ = x.^n',
                   'E0010', "private field 'Carrier.n'", modules=users)
        yield case('private-nested','let a = other.Carrier[input.Input]{n: input.stdin()}\nlet _ = a.n.^token',
                   'E0010',"private field 'Input.token'")
        yield case('no-field-fallback','let a = other.stdin()\nlet _ = a.^token','E0010','unknown struct field')
        yield case('nominal', '^let a: other.Input = input.stdin()', 'E0001','expected')
        yield case('nominal-generic','let a = peer.identity[other.Input](peer.^stdin())', 'E0001','expected',modules=users)
        yield case('two-std-functions','let c: csv.CsvReader = csv.stdin(8)\nlet i: input.Input = input.stdin()\n'
                   'println(6)', expected='6\n',modules=('std/input','std/csv'))
        yield case('builtin-qualified','let _a: fs.ReadError = .InvalidLimit\nlet _b: io.ReadError = .InvalidLimit\n'
                   'println(8)', expected='8\n',modules=('std/io','std/fs'))
        yield case('builtin-short','let a: ^ReadError = .InvalidLimit','E0010',"unknown type 'ReadError'",modules=('std/io','std/fs'))


def digest(b):
    return sha256(b).hexdigest()


def exercise(y, wd, spec, require_hints, driver):
    name, marked, code, expected, aliases = spec
    source = marked.replace('^','').encode()
    entry = 'two-imports.yv' if name.startswith('d23') else 'main.yv'
    (wd / entry).write_bytes(source)
    (wd / 'other.yv').write_bytes(D23['other.yv'] if name.startswith('d23') else SRC['other'])
    (wd / 'peer.yv').write_bytes(SRC['peer'])
    record = dict(name=name,source_sha256=digest(source),code=code or 'accepted')
    def run(args):
        p = subprocess.run(args, cwd=wd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        return p.returncode,p.stdout,p.stderr
    plain = run([y,'check',entry])
    machine = run([y,'check',entry,'--json'])
    j = json.loads(machine[1])
    assert j['source_sha256'] == digest(source) and not machine[2], machine
    record['json_sha256'] = digest(machine[1])
    record['check_stderr'] = plain[2].decode()
    c = wd / 'out.c'
    exe = wd / 'out'
    c.unlink(missing_ok=True)
    exe.unlink(missing_ok=True)
    emit = run([y,'emit-c',entry,'-o','out.c'])
    if code:
        assert marked.count('^')==1 and machine[0]==1 and len(j['diagnostics'])==1, machine
        d = j['diagnostics'][0]
        byte = len(marked.split('^')[0].encode())
        assert d['code']==code and d['primary']['start']==byte and d['file']==entry, (byte,d)
        record['diagnostic'] = d
        assert expected in d['message'], d
        if aliases and require_hints:
            assert d['message'].endswith('; candidates: '+', '.join(repr(a) for a in aliases)), d
        pretty = f"{entry}:{d['line']}:{d['column']}: {code}: {d['message']}\n".encode()
        built = run([y,'build',entry,'-o','out','--release'])
        assert plain==emit==built==(1,b'',pretty), (plain,emit,built,pretty)
        assert not c.exists() and not exe.exists(), name
    else:
        assert machine[0]==0 and j['diagnostics']==[] and plain==emit==(0,b'',b''), (plain,machine,emit)
        record['generated_c_sha256'] = digest(c.read_bytes())
        if driver:
            built = run([y,'build',entry,'-o','out','--release'])
        else:
            built = run(['cc','-std=c17','-fno-strict-aliasing','-DYV_ALLOC_CHECK','-I',HERE.parents[2]/'compiler/runtime',
                         'out.c','-pthread','-lm','-o','out'])
        assert built[0]==0 and not built[1] and not built[2], built
        output = run(['./out'])
        assert output==(0,expected.encode(),b''), output
        record['stdout']=output[1].decode()
    return record


def main():
    if not __debug__:
        raise RuntimeError('run the oracle without Python -O')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('compiler',type=Path)
    p.add_argument('--scratch',type=Path,required=True)
    p.add_argument('--require-hints',action='store_true')
    p.add_argument('--cc',action='store_true',help='use host C for successful cases instead of driver build (optional low-space cross-check)')
    args=p.parse_args()
    y=args.compiler.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True)) as tmp:
        wd=Path(tmp)
        os.environ['TMPDIR']=tmp
        rows=[]
        for spec in cases():
            try:
                rows.append(exercise(y,wd,spec,args.require_hints,not args.cc))
            except Exception:
                print(json.dumps(dict(failed=spec[0],partial=rows),indent=2))
                raise
    for a,b in zip(rows[2:26],rows[26:],strict=True):
        assert a['name'].split('/')[0]==b['name'].split('/')[0]
        assert a['code']==b['code'] and a.get('stdout')==b.get('stdout')
        assert a.get('diagnostic',{}).get('message')==b.get('diagnostic',{}).get('message')
    print(json.dumps(dict(total=len(rows),compiler=digest(y.read_bytes()),
                          counts=Counter(r['code'] for r in rows),require_hints=args.require_hints,
                          passed_programs_backend='cc' if args.cc else 'yavo build --release',cases=rows),indent=2))

if __name__=='__main__':
    main()

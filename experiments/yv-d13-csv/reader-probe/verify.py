from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import csv,io,json,subprocess,os,sys
exe=Path(sys.argv[1]).absolute()
results=[]
def check(name,data,out=b'',err=''):
    with TemporaryDirectory(dir='.') as td:
        path=Path(td)/'test.csv'
        if data=='fifo': os.mkfifo(path)
        elif data=='link': path.symlink_to(exe)
        elif data is not None: path.write_bytes(data)
        p=subprocess.run([exe],cwd=td,capture_output=True,timeout=8,env=dict(os.environ,YAVO_ALLOC_CHECK='1',ASAN_OPTIONS='detect_leaks=0:halt_on_error=1',UBSAN_OPTIONS='halt_on_error=1'))
        if (p.returncode,p.stdout,p.stderr)!=(int(bool(err)),out,(err+'\n' if err else '').encode()):
            print('fail',name,p.returncode,p.stdout[:128],len(p.stdout),p.stderr[:400],len(out),err,file=sys.stderr)
            raise AssertionError(name)
        results.append(dict(name=name,exit=p.returncode,stderr=err,stdout=sha256(p.stdout).hexdigest()))
check('empty',b'')
check('missing',None,err='read:0')
check('fifo','fifo',err='read:0')
check('symlink','link',err='read:0')
check('initial-bom',b'\xef\xbb\xbfa',err='bom:0')
check('quoted-bom',b'"\xef\xbb\xbfa"',b'\xef\xbb\xbfa\n')
check('late-bom',b'X\n\xef\xbb\xbfa',b'X\n\xef\xbb\xbfa\n')
check('rows',b'\r\n\n,"",\r\n""\n"foo""bar","x\ny"\n"a\rb","r\r\n"',b'\n\n,,\n""\n"foo""bar","x\ny"\n"a\rb","r\r\n"\n')
check('nul',b'a\x00b\n',b'a\x00b\n')
check('invalid-first',b'\xff',err='utf8:0')
check('invalid-in-chunk',b'a\nhello\xf0\x9fX',b'a\n','utf8:7')
check('invalid-next',b'a'*65535+b'\n\xff',b'a'*65535+b'\n','utf8:65536')
check('invalid-pending',b'a'*65535+b'\xf0\x9f\x91',err='utf8:65535')
check('invalid-after-chunk',b'a'*131093+b'\x80',err='utf8:131093')
check('exact-cap',b'a'*262144+b'\r\n',b'a'*262144+b'\n')
check('over-cap',b'x\ny\n'+b'a'*262145+b'\n',b'x\ny\n','record-too-large:262148')
check('exact-cap-utf8',b'a'*262141+'玲'.encode(),b'a'*262141+'玲'.encode()+b'\n')
check('over-cap-utf8',b'a'*262143+'玲'.encode(),err='record-too-large:262144')
check('bare-cr-offset',b'x\r\n'+b'a'*65532+b'\r\xff',b'x\n','utf8:65536')
check('bare-cr',b'a'*65535+b'\rb',err='bare-cr:65535')
check('bare-cr-at-eof',b'a'*65535+b'\r',err='bare-cr:65535')
check('bare-quote',b'a'*65535+b'"',err='quote:65535')
check('after-quote',b'"'+b'a'*65534+b'"e',err='after-quote:65536')
check('unclosed',b'"'+b'a'*65535,err='unclosed-quote:65536')
check('too-many',b','*65536,err='too-many-fields:65535')
for i in range(-6,7):
    for n,token in [('lf',b'\n'), ('crlf',b'\r\n'), ('comma',b','), ('utf8-4','🦀'.encode()), ('utf8-3','啊'.encode())]:
        src=b'a'*(65536+i)+token+b'b\n'
        check(f'{n}-{i}',src,src.replace(b'\r\n',b'\n'))
    for n,token in [('doubled',b'""'), ('quoted_crlf',b'\r\n'), ('bare_cr',b'\r')]:
        src=b'"'+b'a'*(65535+i)+token+b'b"'
        check(f'{n}-{i}',src,src+b'\n')
print(json.dumps(dict(scope='Real csv.open/next with public csv.writeRow; true at most once per record, checked repeat EOF and failed reader terminal state; native D12 local-source Yavo generated C.',source=sha256(Path('csv.yv').read_bytes()).hexdigest(),binary=sha256(exe.read_bytes()).hexdigest(),passed=len(results),results=results),indent=2))

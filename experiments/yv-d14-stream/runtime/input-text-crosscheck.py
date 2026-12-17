"""Oracle for input-text-probe.yv, one real pipe per case. No generated corpus files."""
import os, random, select, subprocess, sys
exe = sys.argv[1]
rng = random.Random(1431)
cases = 0
def check(limit, data):
    global cases
    try:
        data.decode('utf-8')
        prefix, error = data, b''
    except UnicodeDecodeError as err:
        prefix, error = data[:err.start], f'utf8:{err.start}\n'.encode()
    p = subprocess.run([exe, str(limit)], input=data, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=5)
    assert (p.returncode, p.stdout, p.stderr) == (0, prefix, error), (
        limit, data[:50], p.returncode, p.stdout[:50], p.stderr[:300], error)
    cases += 1
def paused(chunk, end, expected):
    global cases
    with subprocess.Popen([exe, '65536'], stdin=-1, stdout=-1, stderr=-1) as p:
        try:
            p.stdin.write(b'abc'+chunk)
            p.stdin.flush()
            assert select.select([p.stdout], [], [], 3)[0] and os.read(p.stdout.fileno(), 3) == b'abc'
            if end:
                assert p.poll() is None
                p.stdin.write(end)
                p.stdin.flush()
            assert p.wait(timeout=3) == 0
            assert p.stderr.read() == expected and p.stdout.read() == b''
        finally:
            if p.poll() is None: p.kill()
    cases += 1
for bad in [b'\xc0', b'\xc1', b'\xe0\x80', b'\xed\xa0', b'\xf0\x8f',
            b'\xf4\x90', b'\xf5', b'\xf0\xa0a', b'\xff']:
    paused(bad, b'', b'utf8:3\n')
for lead in [b'\xc2', b'\xe0', b'\xed\x9f', b'\xf0\xa0', b'\xf4\x8f\x80']:
    paused(lead, b'x', b'utf8:3\n')
print('paused stdin: 14/14 immediate valid prefixes, impossible UTF-8 triggers failure without EOF')
alphabet = ['a','\x00','\n','\r','\u007f','\u0080','\u07ff','\u0800','\ud7ff','\ue000','\uffff','\U00010000','\U0010ffff']
for limit in [4,5,6,7,8,9,11,16,33,64,65536]:
    for k in range(18):
        data = ''.join(rng.choices(alphabet, k=k*4)).encode()
        check(limit, data)
        check(limit, data+rng.randbytes(4))
        if k > 0:
            check(limit, data+chr(rng.randint(0x10000,0x10ffff)).encode()[:rng.randint(1,3)])
for b in range(256):
    check(4, b'abc' + bytes([b]) + bytes([rng.randrange(128,192) for _ in range(3)]))
for k in range(4):
    check(65536, b'x'*(65536-k)+'😀'.encode()*20+b'\xf4\x90')
print(f'{cases}/{cases} cases, strict Python UTF-8 valid prefixes + byte errors, text bound, repeated EOF/close')

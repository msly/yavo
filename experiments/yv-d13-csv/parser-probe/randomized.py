from pathlib import Path
import subprocess,random,json,hashlib
r=random.Random(1301); cases=[]; wire=bytearray(); expected=bytearray()
def digest(x): return hashlib.sha256(x).hexdigest()
def field(text,single):
    if text=='' and single or any(c in text for c in '\r\n,"'): return '"'+text.replace('"','""')+'"'
    return text
def quote(text): return '"'+text.replace('"','""')+'"'
for n in range(240):
    fields=[''.join(r.choice(['A','α','\0','\t','😀','你','\r','\n',',','"','""','\r\n','']) for _ in range(r.choice([0,1,2,3,12,20]))) for _ in range(r.randrange(0,11))]
    if n==239: fields=['UTF-8跨块','no,lf','','\r','']
    start=len(wire); starts=[]
    for idx,x in enumerate(fields):
        if idx:wire+=b','
        starts.append(len(wire))
        wire+=(quote(x) if r.randrange(3)==0 else field(x,len(fields)==1)).encode()
    end=len(wire)
    if n!=239: wire+=r.choice((b'\n',b'\r\n'))
    after=len(wire)
    expected+=f'{start}:{end}:{after} '.encode()+''.join(f'{x};' for x in starts).encode()+','.join(field(x,len(fields)==1) for x in fields).encode()+b'\n'
p=subprocess.run(['probe/parts'],input=wire,capture_output=True)
print(p.returncode,p.stderr[:1024])
print(len(wire), len(expected)*65, len(p.stdout))
assert p.returncode==0 and p.stdout==expected*65 and not p.stderr
summary={'seed':1301,'records':240,'widths':[1,65],'invocations':1,'records_checked':240*65,'bytes':len(wire),'input_sha256':digest(wire),'output_sha256':digest(p.stdout),'exit':p.returncode}
print(summary)
Path('probe/randomized.json').write_text(json.dumps(summary,indent=2)+'\n')

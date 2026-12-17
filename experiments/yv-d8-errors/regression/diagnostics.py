"""Run from the fully checked-out baseline repository; paths are corpus-relative."""
import argparse,json,subprocess
from pathlib import Path
P=argparse.ArgumentParser(description=__doc__)
for n in ('old','new'): P.add_argument(n,type=Path)
a=P.parse_args()
note="`try` propagates errors unchanged; use `catch` instead to handle the error or return `err(...)` with the enclosing function's error type."
def check(c,source,mode):
 p=subprocess.run([c,'check',source,*mode],capture_output=True,timeout=30)
 if p.returncode<0: raise RuntimeError((source,p.returncode,p.stderr))
 return p.returncode,p.stdout,p.stderr
report={}
for label,mode in [('plain',[]),('json',['--json'])]:
 expected_changes=[]
 same=0
 for row in json.loads(Path('selfhost/tests/original-corpus.json').read_text())['files']:
  path=row['path']
  if not Path(path).is_file(): raise FileNotFoundError(path)
  x,y=(check(c.resolve(strict=True),path,mode) for c in (a.old,a.new))
  if x==y:
   same+=1
   continue
  if y[0]!=x[0] or y[0]!=1: raise AssertionError((path,x,y))
  if not mode or not y[1]:
   assert x[1]==y[1] and y[2].replace(('; note: '+note).encode(),b'',1)==x[2],(path,x,y)
  else:
   assert x[2]==y[2]
   data=json.loads(y[1]); found=False
   for d in data['diagnostics']:
    if d.get('code')=='E0001' and d.get('notes')==[note]:
     d['notes']=[];found=True
   assert found and json.loads(x[1])==data,(path,x,y)
  expected_changes.append(path)
 report[label]={'byte_identical':same,'only_explicit_try_error_type_hint':expected_changes,'total':same+len(expected_changes)}
print(json.dumps(report,indent=2))

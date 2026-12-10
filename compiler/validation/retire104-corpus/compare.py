from pathlib import Path
import difflib,json,os,sys,time
sys.dont_write_bytecode=True
ROOT=Path.cwd().resolve();sys.path.insert(0,str(ROOT/'tools/ci'))
import csv_support as support
OUT=Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True,exist_ok=True)
MANIFEST=ROOT/'selfhost/tests/original-corpus.json'
EXPECTED='a6fef66afce2c2e2d87c6a7df3cd5b98e5bb33f41516c4e945db88931d5669b0'
assert support.digest(MANIFEST)==EXPECTED
cases=json.loads(MANIFEST.read_bytes())['files']
assert len(cases)==622 and sum(r['stage0_accepted'] for r in cases)==394
compilers={'old':ROOT/'build/full103-sourcefree/compiler/target/ci/selfhost/run-937cii39/stages/stage2/yavo-selfhost','new':Path(sys.argv[2]).resolve()}
identities={role:support.identity(path) for role,path in compilers.items()}
configuration={'schema':'yavo-retire104-raw-corpus-differential/1','manifest':support.identity(MANIFEST),'compilers':identities,'expectation_source':'frozen original corpus classifications; old C and original Yavo positions, never candidate-derived expected bytes','formal_bootstrap_claim':False}
if (OUT/'inputs.json').exists():assert json.loads((OUT/'inputs.json').read_bytes())==configuration
else:support.save(OUT/'inputs.json',configuration)
(OUT/'original-corpus.json').write_bytes(MANIFEST.read_bytes())
env={k:v for k,v in os.environ.items() if k not in ('YAVO_CC','YAVO_ALLOC_CHECK','LD_PRELOAD','LD_LIBRARY_PATH')}
rows=[]
for index,case in enumerate(cases):
 place=OUT/f'{index:04d}'; source=ROOT/case['path'];assert support.digest(source)==case['sha256'],case['path']
 receipt=place/'row.json'
 if receipt.exists():
  row=json.loads(receipt.read_bytes());assert row['source']['sha256']==case['sha256'];rows.append(row);continue
 place.mkdir(exist_ok=True);(place/'source.yv').write_bytes(source.read_bytes())
 row={'index':index,'path':case['path'],'source':support.identity(source),'source_snapshot':support.identity(place/'source.yv'),'expected_accept':case['stage0_accepted'],'roles':{}}
 streams={}
 for role,compiler in compilers.items():
  check,out,err=support.execute([compiler,'check',source],place/(role+'-check'),ROOT,env,{'PATH':'','YAVO_NO_CACHE':'1'},60)
  row['roles'][role]={'check':check};streams[role]=(out,err)
  assert check['launch_error'] is None and not check['timed_out'],(index,role,check)
  if case['stage0_accepted']:
   cfile=place/(role+'.c')
   emit,eo,ee=support.execute([compiler,'emit-c',source,'-o',cfile],place/(role+'-emit'),ROOT,env,{'PATH':'','YAVO_NO_CACHE':'1'},60)
   row['roles'][role]['emit']=emit
   if cfile.is_file():row['roles'][role]['c']=support.identity(cfile)
 row['classification_matches']=(all(v['check']['exit_code']==(0 if case['stage0_accepted'] else 1) for v in row['roles'].values()))
 row['check_streams_equal']=streams['old']==streams['new']
 if case['stage0_accepted'] and all('c' in v for v in row['roles'].values()):
  old=(place/'old.c').read_bytes();new=(place/'new.c').read_bytes();row['c_equal']=old==new
  if old!=new:
   (place/'c.diff').write_text(''.join(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),fromfile='old.c',tofile='new.c')),encoding='utf-8')
 else:row['c_equal']=None
 support.save(receipt,row);rows.append(row)
 if (index+1)%50==0:print(json.dumps({'processed':index+1,'classification_mismatches':sum(not r['classification_matches'] for r in rows),'c_changes':sum(r['c_equal'] is False for r in rows)}),flush=True)
assert all(support.identity(path)==identities[role] for role,path in compilers.items())
assert all(support.digest(ROOT/r['path'])==r['sha256'] for r in cases)
summary={'schema':configuration['schema'],'status':'compared','total':len(rows),'accepted':sum(r['expected_accept'] for r in rows),'classification_mismatches':[r['path'] for r in rows if not r['classification_matches']],'check_stream_changes':[r['path'] for r in rows if not r['check_streams_equal']],'c_equal':sum(r['c_equal'] is True for r in rows),'c_changes':[{'index':r['index'],'path':r['path'],'source_sha256':r['source']['sha256'],'old_c_sha256':r['roles']['old'].get('c',{}).get('sha256'),'new_c_sha256':r['roles']['new'].get('c',{}).get('sha256')} for r in rows if r['c_equal'] is False],'emit_failures':[r['path'] for r in rows if r['expected_accept'] and (r['c_equal'] is None or any(v['emit']['exit_code']!=0 for v in r['roles'].values()))],'inputs_unchanged':True,'independent_derivation':'pending; no golden updates performed'}
support.save(OUT/'report.json',summary)
print(json.dumps(summary,ensure_ascii=False),flush=True)

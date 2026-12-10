"""Independent oracle: consume old C and original source only, then compare candidate."""
from pathlib import Path
import hashlib,json,re,sys
ROOT=Path.cwd().resolve();sys.path.insert(0,str(ROOT/'tools/ci'))
import csv_support as support
OUT=Path(sys.argv[1]).resolve()
CALL=re.compile(r'(?P<prefix>\byv_arena_(?P<op>get|remove)\([^;\n]*?, )(?P<line>\d+), (?P<column>\d+)(?P<suffix>\))')
# Bounded source grammar used by the actual corpus receivers: name, field chain,
# and a function/qualified-function call with one bare or &name argument. Nested
# calls, indexing or parenthesized receivers are deliberately unresolved.
RECEIVER=re.compile(r'(?P<receiver>[A-Za-z_][A-Za-z_0-9]*(?:\.[A-Za-z_][A-Za-z_0-9]*)*(?:\((?:&?[A-Za-z_][A-Za-z_0-9]*)?\))?)\.\s*$')
METHODS={'get':{'get','getMut','getCopy','has'},'remove':{'remove'}}
results=[];unresolved=[];events=[]
for receipt in sorted(OUT.glob('*/row.json')):
 row=json.loads(receipt.read_bytes())
 if not row['expected_accept']:continue
 place=receipt.parent;old=(place/'old.c').read_bytes();source=(place/'source.yv').read_bytes()
 assert support.sha(old)==row['roles']['old']['c']['sha256']
 assert support.sha(source)==row['source']['sha256']
 lines=source.decode().splitlines();edits=[]
 def amend(match):
  line,column=int(match['line']),int(match['column'])
  try:
   assert 1<=line<=len(lines)
   text=lines[line-1];start=column-1;method=re.match(r'[A-Za-z_][A-Za-z_0-9]*',text[start:])
   assert method and method[0] in METHODS[match['op']]
   receiver=RECEIVER.search(text[:start]);assert receiver
   pos=receiver.start('receiver');assert pos==0 or text[pos-1] not in '.)]_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
   predicted=pos+1
   event={'path':row['path'],'old_c_line':old[:match.start()].count(b'\n')+1,
          'runtime_operation':match['op'],'method':method[0],
          'original_source_line':text,'receiver':receiver['receiver'],
          'old_position':[line,column],'independently_derived_position':[line,predicted],
          'old_call_fragment':match[0]}
   edits.append(event);events.append(event)
   return match['prefix']+str(line)+', '+str(predicted)+match['suffix']
  except (AssertionError,IndexError) as error:
   unresolved.append({'path':row['path'],'old_position':[line,column],'old_call':match[0]})
   return match[0]
 # At this point no new C has been opened or inspected by this oracle.
 derived=CALL.sub(amend,old.decode()).encode()
 expected_path=place/'expected-from-old.c';expected_path.write_bytes(derived)
 expected=support.identity(expected_path)
 # Candidate output is only read after expected bytes have been finalized.
 actual=(place/'new.c').read_bytes()
 results.append({'index':row['index'],'path':row['path'],'source_sha256':row['source']['sha256'],
                 'old_c':row['roles']['old']['c'],'expected_from_old':expected,
                 'actual_new_c':row['roles']['new']['c'],'matches_independent_expectation':actual==derived,
                 'runtime_position_edits':len(edits)})
report={'schema':'yavo-retire104-independent-arena-position-derivation/1','oracle_inputs':'old.c + original source.yv only; new.c is compared after expected-from-old.c is written','allowed_methods':sorted(set().union(*METHODS.values())),'source_grammar':'identifier / field chain / function or qualified-function call with zero or one bare/&name argument; all more complex receivers fail closed','sources':len(results),'changed_sources':sum(r['runtime_position_edits']>0 for r in results),'position_edits':len(events),'matched':sum(r['matches_independent_expectation'] for r in results),'unresolved':unresolved,'unrelated_changes':[r['path'] for r in results if not r['matches_independent_expectation']],'edits':events,'results':results,'golden_files_changed':False}
support.save(OUT/'position-derivation.json',report)
r=json.loads((OUT/'report.json').read_bytes());r['independent_derivation']={k:report[k] for k in ('sources','changed_sources','position_edits','matched','unresolved','unrelated_changes','golden_files_changed')};r['status']='passed' if not r['classification_mismatches'] and not r['check_stream_changes'] and not r['emit_failures'] and not unresolved and not report['unrelated_changes'] else 'failed';support.save(OUT/'report.json',r)
print(json.dumps({k:report[k] for k in ('sources','changed_sources','position_edits','matched','unresolved','unrelated_changes','golden_files_changed')}))

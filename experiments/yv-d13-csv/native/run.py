"""Run three public yavo test invocations in one clean project. Not production code."""
import os, tempfile, pathlib, subprocess, json, hashlib, shutil, sys
P=pathlib.Path
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def snapshot(parent):
    return {p.name:(sha(p),p.stat().st_ino,p.stat().st_mtime_ns) for p in sorted(parent.iterdir())}
def main():
    compiler=P(sys.argv[1]).resolve(strict=True)
    home=P(sys.argv[2]).resolve(strict=True)
    fixture=P(sys.argv[3]).resolve(strict=True)
    assert (home/'toolchains'/'zig-x86_64-linux-0.17.1'/'zig').is_file()
    result={'compiler_sha256':sha(compiler),'clean_project':True,'checks':[]}
    assert shutil.disk_usage('.').free>=3_500_000_000
    with tempfile.TemporaryDirectory(prefix='csv tests ',dir=P.cwd()) as td:
        base=P(td)
        d=base/'sample project'
        d.mkdir()
        for p in fixture.iterdir():
            if p.name in ('chunks_test.yv','errors_test.yv','reader_test.yv','records.csv'):
                shutil.copyfile(p,d/p.name)
                (d/p.name).chmod(0o444)
        snap=snapshot(d)
        assert len(snap)==4
        result['inputs_sha256']={name:t[0] for name,t in snap.items()}
        env={k:v for k,v in os.environ.items() if not k.startswith(('YAVO_', 'ZIG_'))}
        env.update(YAVO_HOME=str(home),ZIG_GLOBAL_CACHE_DIR=str(base/'global'),ZIG_LOCAL_CACHE_DIR=str(base/'local'),TMPDIR=str(base))
        for cmd in (['test'], ['test','--json'],['test','--','errors_test.yv']):
            p=subprocess.run([str(compiler),*cmd],cwd=d,env=env,timeout=360,capture_output=True,text=True)
            if p.returncode or p.stderr:
                print(p.stdout,p.stderr,file=sys.stderr)
                raise RuntimeError((cmd,p.returncode))
            names=['chunks_test.yv','errors_test.yv','reader_test.yv'] if '--' not in cmd else ['errors_test.yv']
            if '--json' in cmd:
                records=[json.loads(line) for line in p.stdout.splitlines()]
                assert records[-1]==dict(schema='yavo-test/v1',event='summary',total=3,passed=3,failed=0)
                assert [r['path'] for r in records[:-1]]==names
                assert all(r['status']=='pass' and r['stage']=='run' and r['code']==r['signal']==0 and not any(r[k] for k in ['out_truncated','err_truncated','stdout','stderr']) for r in records[:-1])
            else:
                rows=p.stdout.splitlines()
                assert rows[-1]==f'tests: {len(names)}, {len(names)} passed, 0 failed'
                assert len(rows)==len(names)+1
                assert all(row.startswith('PASS "'+name+'" (') for row,name in zip(rows,names))
            assert snapshot(d)==snap
            assert shutil.disk_usage('.').free>3_000_000_000
            result['checks'].append(dict(argv=cmd,stdout=p.stdout,stderr=p.stderr,exit=p.returncode,inputs_unchanged=True))
            print(cmd,'passed',file=sys.stderr)
    print(json.dumps(result,indent=2,sort_keys=True))
if __name__=='__main__': main()

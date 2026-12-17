#!/usr/bin/env python3
"""Run the existing Linux packaging and guide verifier against a local D31 seed."""
import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tarfile

ROOT=Path(__file__).resolve().parents[2]
D31='0fa2b6a44133c0a844387f50ad2f32f76364d67e'
BINARY='58f27845c34fee32967b98b50e8b38839c6397af416826e9c1a6ab8b4c8e69dd'
CHECKER=('agent_docs.py','agent-doc-cases.json','selfhost_driver.py','csv_support.py')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return sp.check_output(['git',*args],cwd=ROOT)


def budget(folder):
    st=os.statvfs(folder)
    assert st.f_favail>=150_256 and st.f_bavail*st.f_frsize>=3_150_000_000


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--existing-seed',required=True,type=Path)
    ap.add_argument('--scratch',required=True,type=Path,
                    help='new directory, with its existing guarded parent')
    ap.add_argument('--manifest-only',action='store_true',
                    help='check archive and frontend but do not build guide examples')
    a=ap.parse_args()
    if not __debug__:
        raise RuntimeError('assertions required')
    seed_dir=a.existing_seed.resolve(strict=True)
    work=a.scratch.resolve()
    assert sha((seed_dir/'yavo').read_bytes())==BINARY
    assert git('merge-base','--is-ancestor',D31,'HEAD')==b''
    assert git('diff','--name-only',D31,'--','selfhost','std','compiler','tools/ci',
               'tools/release/package.py','tools/release/pipeline.py',
               'install.sh','install.ps1')==b''
    budget(work.parent)
    work.mkdir()
    out=work/'archives'
    env=dict(os.environ,YAVO_NO_CACHE='1',PYTHONDONTWRITEBYTECODE='1',TMPDIR=str(work))
    def run(args,cwd=ROOT):
        p=sp.run(args,cwd=cwd,env=env,capture_output=True,timeout=300)
        assert p.returncode==0,(args,p.stderr)
        return p.stdout
    pkg_log=run([sys.executable,'-B',ROOT/'tools/release/package.py','--trial',seed_dir,'--output',out])
    release=ROOT/'tools/release'
    sys.path.insert(0,str(release))
    pipeline=importlib.import_module('pipeline')
    meta=pipeline.verify_bundle(out,'x86_64-linux','trial-'+BINARY[:12],'unverified')
    archive=out/meta['asset']
    assert not (ROOT/'build/release').exists(), 'trial wrote outside its private output'
    stem=meta['asset'].removesuffix('.tar.gz')
    with tarfile.open(archive,'r:gz') as tar:
        members=tar.getnames()
        raw_guide=tar.extractfile(stem+'/AGENTS.md').read()
        raw_compiler=tar.extractfile(stem+'/yavo').read()
        hello=tar.extractfile(stem+'/hello.yv').read()
        checksum=tar.extractfile(stem+'/SHA256SUMS').read()
    assert sha(raw_compiler)==BINARY and raw_guide==(release/'AGENTS.md').read_bytes()
    assert raw_guide.count(b'## Embedded std API')==1
    assert not any(x.endswith('.py') for x in members)
    isolated=work/'extracted'
    isolated.mkdir()
    compiler=isolated/'yavo'
    compiler.write_bytes(raw_compiler)
    compiler.chmod(0o700)
    source=isolated/'hello.yv'
    source.write_bytes(hello)
    assert run([compiler,'check',source],isolated)==b''
    report=dict(archive=meta,files=[m.split('/',1)[1] for m in members],
                official_trial_output=pkg_log.decode(), guide_sha256=sha(raw_guide),
                compiler_sha256=BINARY, internal_sha256_list=checksum.decode(),
                frontend_check=True, guide_gate=None, hello_run=None)
    if not a.manifest_only:
        budget(work)
        # Relocate only the pinned files the unchanged pipeline imports.
        # A sparse checkout does not have to materialize tools/ci's historical
        # fixture and receipt directories to use this actual guide gate.
        pinned_ci=work/'ci-mirror/tools/ci'
        pinned_ci.mkdir(parents=True)
        provenance={}
        for file in CHECKER:
            data=git('show',D31+':tools/ci/'+file)
            (pinned_ci/file).write_bytes(data)
            provenance[file]=sha(data)
        pipeline.ROOT=pinned_ci.parents[1]
        guide_work=work/'official-guide'
        guide_work.mkdir()
        pipeline.check_bundled_guide(archive,'x86_64-linux',guide_work)
        receipt_path=guide_work/'guide/receipt.json'
        guide_receipt=json.loads(receipt_path.read_text())
        assert guide_receipt['passed']==guide_receipt['total']==12
        assert guide_receipt['compiler_sha256']==BINARY and guide_receipt['guide_sha256']==sha(raw_guide)
        report['guide_gate']={'passed':12,'receipt_sha256':sha(receipt_path.read_bytes()),'sources':provenance}
        native=run([compiler,'run',source],isolated)
        assert native==b'Hello, Yavo!\n'
        report['hello_run']=native.decode()
    (work/'package-receipt.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()

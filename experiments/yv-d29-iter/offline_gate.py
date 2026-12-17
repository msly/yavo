#!/usr/bin/env python3
"""Run historical gates with only unsupported LeakSanitizer disabled."""
import os
from pathlib import Path
import sys

name=sys.argv.pop(1)
scripts={
    "migration-check":"examples/migration-check/check.py",
    "iter01":"experiments/abstractions-2026-12-14/iter01/check.py",
    "collections01":"experiments/abstractions-2026-12-14/collections01/check.py",
}
src=Path(__file__).resolve().parents[2]/scripts[name]
text=src.read_text()
old='ASAN_OPTIONS="detect_leaks=1:halt_on_error=1"'
new='ASAN_OPTIONS="detect_leaks=0:halt_on_error=1"'
if name in {"migration-check","iter01"}:
    assert text.count(old)==1, "historical sanitizer options changed"
    text=text.replace(old,new)
else:
    statement='run = runpy.run_path(str(HERE.parent / "iter01/check.py"))["run"]'
    assert text.count(statement)==1 and old not in text
    support=src.parents[1]/"iter01/check.py"
    dependency=support.read_text()
    assert dependency.count(old)==1
    helpers={"__name__":"_offline_iter_support","__file__":str(support)}
    exec(compile(dependency.replace(old,new),str(support),"exec"),helpers)
    text=text.replace(statement,"run = historical_iter_run")
os.environ.update(ASAN_OPTIONS="detect_leaks=0:halt_on_error=1",UBSAN_OPTIONS="halt_on_error=1",YAVO_ALLOC_CHECK="1")
sys.argv[0]=str(src)
scope={"__name__":"__main__","__file__":str(src)}
if name=="collections01":
    scope["historical_iter_run"]=helpers["run"]
exec(compile(text,str(src),"exec"),scope)

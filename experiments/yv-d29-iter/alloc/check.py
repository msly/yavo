#!/usr/bin/env python3
"""Count program allocator calls in a generated-C measurement interval."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp

here = Path(__file__).resolve().parent
root = here.parents[2]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument("yavo", type=Path)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
o = a.out.resolve(strict=True)
compiler = a.yavo.resolve(strict=True)
original, measured, binary = (o/n for n in ("probe.c","probe-measured.c","probe"))
sp.run([compiler,"check",here/"probe.yv"],check=True,timeout=30)
sp.run([compiler,"emit-c",here/"probe.yv","-o",original],check=True,timeout=30)
source=original.read_text()
begin="D29_ALLOCATION_MEASUREMENT_BEGIN"
end="D29_ALLOCATION_MEASUREMENT_END"
assert source.count(begin)==source.count(end)==1 and source.index(begin)<source.index(end)
assert "yv_box_alloc(" not in source and "yv_string_clone(" not in source
# The marked statement starts a read-only window walk after construction.
# End measurement before the second marker's statement or any teardown.
lines=source.splitlines(keepends=True)
for i in range(len(lines)-1,-1,-1):
    if end in lines[i]:
        lines.insert(i,"d29_alloc_stop();\n")
    if begin in lines[i]:
        lines.insert(i,"d29_alloc_start();\n")
prefix="extern void d29_alloc_start(void);\nextern void d29_alloc_stop(void);\nextern void d29_alloc_control(void);\n"
def trial(c_text, expected):
    measured.write_text(prefix+c_text)
    sp.run(["cc","-std=c17","-O0","-DYV_ALLOC_CHECK","-fno-strict-aliasing","-I",root/"compiler/runtime",
            measured,here/"wrap.c","-Wl,--wrap=malloc","-Wl,--wrap=calloc","-Wl,--wrap=realloc",
            "-pthread","-lm","-o",binary],check=True,timeout=40)
    result=sp.run([binary],check=True,capture_output=True,timeout=10)
    # (2+3+2) + (3+5+3) per traversal.
    assert result.stdout==f"{begin}\n{end}\n2304\n".encode(), result.stdout
    assert result.stderr==expected, result.stderr
    return result
instrumented=''.join(lines)
result=trial(instrumented,b"malloc=0 calloc=0 realloc=0\n")
assert instrumented.count("d29_alloc_start();")==1
control=trial(instrumented.replace("d29_alloc_start();","d29_alloc_start(); d29_alloc_control();"),
              b"malloc=1 calloc=0 realloc=0\n")
print(json.dumps(dict(compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest(),
 generated_c_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),traversals=128, windows=256,
 eof_calls=128, cloned_strings=source.count("yv_string_clone("), box_allocations=source.count("yv_box_alloc("),
 allocator_calls=result.stderr.decode().strip(), positive_control=control.stderr.decode().strip(), stdout=result.stdout.decode()),indent=2))

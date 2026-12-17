#!/usr/bin/env python3
"""Compare the generated migration window bodies modulo C symbol numbering."""
import hashlib
import json
import re
from pathlib import Path
import sys

def inspect(path):
    source=Path(path).read_text()
    matches=re.finditer(r'^static sh_optional_\d+ sh_fn_\d+\([^\n]+\)\n\{',source,re.M)
    hits=[]
    for match in matches:
        depth=1
        for tok in re.finditer(r"[{}]",source[match.end():]):
            depth+=(tok.group()=='{')-(tok.group()=='}')
            if depth==0:
                body=source[match.start():match.end()+tok.end()]
                if body.count("yv_vec_slice(")==1 and "sh_type_0 *" in body.splitlines()[0]:
                    hits.append(body)
                break
    assert len(hits)==1,(path,len(hits))
    body=hits[0]
    mapping={}
    def rename(m):
        name=m.group()
        if name not in mapping: mapping[name]=f"sym{len(mapping)}"
        return mapping[name]
    normalized=re.sub(r'\b(?:sh_fn|v|t|return)_\d+\b',rename,body)
    assert not any(k in normalized for k in ('yv_box_alloc(', '_clone(', 'malloc('))
    return dict(c_sha256=hashlib.sha256(source.encode()).hexdigest(),
        window_sha256=hashlib.sha256(normalized.encode()).hexdigest(),
        window_slice_calls=body.count('yv_vec_slice('))
old,new=map(inspect,sys.argv[1:])
assert old["window_sha256"]==new["window_sha256"],(old,new)
print(json.dumps(dict(public=old,candidate=new,window_body_equal_modulo_symbols=True),indent=2))

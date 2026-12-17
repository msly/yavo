# YV-D1 measurements, Linux x64

These are local results, not publication receipts.

## Log CLI

Same 46,792,759-byte immutable synthetic input, eight paired orders including
two warmups per arm, and six measured A/B or B/A pairs on the same host and
CPU. Both Release applications matched every frozen correctness case before
timing, and each sample matched the same exact output. The optimized application
uses one reusable String and a borrowed first field.

* Wall median: 213.666 → 86.630 ms (−59.46%). Ranges: 185.654–256.542 →
  76.805–91.503 ms; MAD: 18.197 → 4.783 ms.
* Child peak RSS median: 5,610 → 5,732 KiB; highest sample: 5,708 → 5,768 KiB.
* Read-buffer growth under the independent 100,000 × 32-byte test:
  100,000 → 1 runtime realloc calls. This is not an all-process allocation total.

## Compiler lookup / registration

Compiler-only comparison against the unchanged 985e28dc compiler. The reused
front-end instrument measures load/parse, registration, interleaved checking
and function-body C emission, C finalization, and the external Zig invocation
directly; it does not subtract `check` from `emit-c` to infer codegen. Five
alternating rounds on the 48-module synthetic workload. Cold uses a fresh Zig
cache, warm uses a cache primed per arm and an actual source edit.

| Operation | Median wall before → after | Wall range before / after | Peak RSS median before → after |
| --- | --- | --- | --- |
| check (uninstrumented) | 22.259 → 18.861 ms | 19.552–26.168 / 12.955–20.801 ms | 8,500 → 8,504 KiB |
| emit-c (uninstrumented) | 19.397 → 16.299 ms | 18.412–20.833 / 15.509–20.926 ms | 8,488 → 8,540 KiB |
| Release, fresh Zig cache | 4,836.258 → 4,794.106 ms | 4,682.159–5,020.365 / 4,498.283–5,011.561 ms | 212,004 → 210,624 KiB |
| Release, edited, primed cache | 777.723 → 734.961 ms | 729.300–821.510 / 696.553–841.436 ms | 104,148 → 104,148 KiB |

Registration in check/emit-c dropped from roughly 2.6 ms to 1.0–1.2 ms.
Zig alone took about 4.8 s cold; end-to-end cold-build ranges overlap and do
not support a meaningful cold-build speedup claim. The CLI runtime comparison
is a separate experiment; neither experiment ranks Yavo against other languages.

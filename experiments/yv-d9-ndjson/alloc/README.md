# D9 allocator census (Linux x86-64)

This is a separate run, **not** the timed binaries. Apply the [paired
benchmark setup](../bench/README.md) first, including `freeze.py`. Use
`ZIG` for the absolute path to the pinned 0.17.1 binary. Run outside the timing
window. To measure only selected scales, append e.g. `1MiB 64MiB`.

```sh
cd "$NEW/experiments/yv-d9-ndjson/alloc"
export ZIG_GLOBAL_CACHE_DIR="$T/count-global" ZIG_LOCAL_CACHE_DIR="$T/count-local"
python3 -B count.py --root "$BASE" --yavo "$CC8" --zig "$ZIG" --inputs "$T/in" > "$T/d8-counts.json"
python3 -B count.py --root "$NEW"  --yavo "$CC9" --zig "$ZIG" --inputs "$T/in" > "$T/d9-counts.json"
```

* The two matching self-hosted compilers emit the real CLI from their
  respective roots. Each temporary build uses Zig Release flags plus
  `YV_ALLOC_CHECK`. Only a private copy of the same runtime header is
  instrumented. The raw reports include SHA256 of the emitted C, runtime,
  compiler, app, Zig, probes and benchmark oracle.
* Each input's size/hash and each result's stdout length/hash, exact stderr
  and status must match. Separate controls check malformed **unselected**
  data (exit 3, line 2 byte 14) and skip recovery with a later escaped
  duplicate key (exit 0, last value wins). An inherited descriptor receives
  the counters, separate from the captured stdout/stderr.
* `calls = fresh + resize`. Fresh counts malloc, calloc and realloc(NULL,n);
  resize counts realloc(non-NULL,n) even if in place, including shrink.
  Count only direct requests in the emitted translation unit, not libc's
  internal work, mmap or driver allocations. Zero-sized or failed requests
  abort this probe. Non-null frees must balance fresh blocks except for
  the explicitly counted process-lifetime argv array. This is not a memory
  safety proof. `requested` sums all requested sizes, including full resize
  targets. It is **not** live bytes, copied bytes or peak RSS.
* Each `grow_sites` entry is `[fresh, resize, requested]` for one Yavo
  file:line:column as passed to the runtime's generic container growth path.
  These are a subset of the overall totals (e.g. argv and direct line-buffer
  shrink requests are outside the growth path).

## Observed calls and cumulative requested bytes

| Input | D8 calls | Round 1 calls | Fewer | D8 bytes | Round 1 bytes |
|---|---:|---:|---:|---:|---:|
| 1MiB | 31,447 | 15,408 | 51.00% | 1,982,468 | 1,112,672 |
| 8MiB | 251,415 | 123,152 | 51.02% | 15,851,652 | 8,894,432 |
| 64MiB | 2,011,159 | 985,104 | 51.02% | 126,805,124 | 71,148,512 |
| long-msg | 2,022 | 988 | 51.14% | 42,067,680 | 25,235,788 |
| long-ignored | 2,000 | 988 | 50.60% | 16,901,868 | 16,847,188 |
| d8 | 65,543 | 24,584 | 62.49% | 1,671,532 | 229,804 |
| unicode | 1,458,892 | 729,453 | 50.00% | 34,284,180 | 8,389,124 |
| wide | 15,412 | 6,173 | 59.95% | 378,164 | 101,028 |

On the 131,073-row primary input, the 1,026,055 fewer requests reconcile exactly:

* JSON string decoding: 1,091,589 → 458,752 (plain selected strings use
  borrowed text; escaped values still decode). Plain ignored keys were
  already borrowed in D8.
* Span vector: 131,073 → 1. Row vector and numeric token copies: 262,146 → 0.
* CSV buffer growth including delimiters: unchanged at 526,343. The 50,176
  separator growth calls now in the CLI were previously in `csv.encodeRow`;
  moving them is not a reduction. Eight startup/input requests remain.

Fresh blocks fall from 786,447 to 196,619 and resizes from 1,224,712 to
788,485. On the ignored long line the reader buffer dominates, so halving
the call count saves only 0.32% of cumulative requested bytes.

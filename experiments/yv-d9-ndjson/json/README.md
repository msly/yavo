# D9 selection and string operations

`json.selectObjectInto(text, fields, maxDepth, &slots)` reuses a caller's
`Vec[JsonSpan]`. On success its length is exactly the number of requested
fields; each absent field has both offsets -1. On error its length is zero
(including errors before parsing begins or after the last field). Capacity
may be retained, but neither the source nor names are retained. As with
`selectObject`, use offsets only with the original unchanged input.

**Public import regression**, from the project root with a fresh output
directory and the candidate compiler. The S1 executable SHA-256 was
`74e119edf43fabd394a573f220b8c7686fab415ae04e0fa283bd23701e651a26`.
The following passed: 256 growth/reuse/shrink/empty cycles, seven errors
(code, original byte offset and no stale output), and subsequent success.
LSan is disabled under ptrace; the runtime's live-block check is enabled.

```sh
D=$(mktemp -d)
"$D9" emit-c experiments/yv-d9-ndjson/json/reuse.yv -o "$D/probe.c"
gcc -std=c17 -O1 -no-pie -fsanitize=address,undefined -fno-sanitize-recover=all \
  -DYV_ALLOC_CHECK -Icompiler/runtime "$D/probe.c" -o "$D/probe" -lm -pthread
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  YAVO_ALLOC_CHECK=1 "$D/probe"
```

**Operation counts**, not timing or an independent allocator benchmark:
use D8's compiler and the eight frozen input files described in ../bench.

```sh
python3 -B experiments/yv-d9-ndjson/json/profile.py "$D8" "$INPUTS" > "$D/profile.json"
cmp "$D/profile.json" experiments/yv-d9-ndjson/json/operations-round1.json
```

For each arm the probe copies the real CLI, csv and json sources to an
isolated directory, replacing only those two imports with local ones so the
same D8 compiler emits both arms. It instruments temporary C and a temporary
runtime header; it never edits repository sources. It checks all input and
output SHA-256 digests and accepts no diagnostics other than its counters.
The counters describe execution of generated statements, not CPU cycles or
libc calls after optimization. `byte_growths` and `span_growths` count
initial allocations plus capacity expansions in the JSON module on valid
records. `decoded_bytes` counts decoder byte pushes, including key decoding.

On the 64 MiB input, both versions visit 1,703,940 values, validate 1,441,797
strings and compare 655,363 root keys against requested fields. The integrated
candidate eliminates 655,363 repeat escape searches in keys, reduces string
comparison calls from 2,621,452 to 655,363 via length checks, and grows span
storage once instead of 131,073 times. The writer's borrowed plain fields cut
projected string decoding from 262,146 to 65,536 calls. On the Unicode input
both versions still decode 45,590 escaped keys. For every input the probe
requires equal value visits, validation scans, root-key and escaped-key counts.

# D9 independent Linux CLI gate

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

The oracle has no Yavo imports or candidate-generated expectations. It constructs
objects from named JSON lexemes and decodes only the string values with Python;
non-strings retain their original spelling, including nested whitespace. The last
decoded key wins. Python's CSV dialect with CRLF recognizes either CR or LF as
data requiring quotes; only the final record terminator is changed to LF.

The 96 deterministic checks (including a 520-record mixed stream) compare
status, stdout and stderr byte-for-byte. They include 37 manually marked byte
offsets in physical line 3, each retested in skip mode; invalid *unselected*,
overwritten and nested fields; nesting at 64 and 65 containers; escaped aliases;
single-empty versus missing columns; invalid UTF-8 and error precedence. The
gate fails if the sequence of labels, arguments, input and output hashes,
status, stderr or the offset table differs from the frozen oracle.

Seven more checks cover a preclosed pipe, /dev/full, EPIPE after successful
live rows and four RLIMIT_FSIZE cuts (including a partial UTF-8 character).
A separate Release-only probe feeds 65,536 1 KiB records to a child capped at
16 MiB of **address space**, not RSS. 1,024 invalid unselected values must be
skipped; the exact 64,512 rows and summary must match. This tests bounded
streaming with fixed-size rows, not a per-line limit or a peak-memory estimate.
The Python driver holds its fixture outside that child. ASan reserves a large
virtual address range, so it runs the first 103 checks without that cap.

Use the stock compiler matching **each** checkout (including embedded std),
its normal Release path and the same gate for both binary pairs. From repo root:

```sh
V=experiments/yv-d9-ndjson/verify
python3 -B "$V/gate.py" | cmp - "$V/oracle.json"
# Set YAVO to a matching self-hosted compiler, W to an isolated scratch directory.
"$YAVO" build examples/ndjson-to-csv/main.yv --release -o "$W/release"
python3 -B "$V/gate.py" "$W/release"
"$YAVO" emit-c examples/ndjson-to-csv/main.yv -o "$W/cli.c"
gcc -std=gnu11 -O1 -g -fno-omit-frame-pointer -no-pie -fno-strict-aliasing \
    -DYV_ALLOC_CHECK -Icompiler/runtime -fsanitize=address,undefined \
    -fno-sanitize-recover=all "$W/cli.c" -pthread -lm -o "$W/san"
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
    YAVO_ALLOC_CHECK=1 python3 -B "$V/gate.py" --sanitized "$W/san"
```

LSan is disabled because the execution sandbox cannot run its process scan.
No claim of LSan coverage or performance timing is made by this gate.

## Recorded run

D8 `be4898c` (compiler `c6021629…`) and D9 trial 1
(`std/json.yv` `97ee4841…`, `std/csv.yv` `bbfeeac6…`, CLI
`2cf39325…`; compiler `74e119ed…`) each passed **104/104 Release**
and **103/103 GCC ASan+UBSan** checks. The four JSON receipts include
binary digests. For each mode all fields except the binary digest match
between revisions. The Release probe produced the same stdout SHA-256
`77fa6d486114a5e686aea058b6d0b3154a14e1be55b49cf5880a96c4f6396e6b`.

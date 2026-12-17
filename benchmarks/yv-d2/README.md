# YV-D2: offline Linux acceptance and scaling

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

These tests consume only the public executables. They never ask an application
to generate its own expected output. No web service, CI, Rust, or external
NDJSON/CSV processor participates in the measured path.

## Freeze

* D1's `golden.json`, generator, meter and runner are unchanged. The two
  comparisons deliberately answer different questions. Original → D2 uses
  the 985e28dc compiler and first working log CLI versus the D2 compiler
  and current CLI. D1 → D2 builds *identical* log CLI source at d4180c7c
  and D2. `same_source.py` verifies the input pairs before copying their
  after arms into a fresh, relabelled pair. No mutation of prior runs.
* The new CLI has no D1 counterpart. Its measurements are a **scaling
  test**, not a fabricated before/after speedup. Forty small checks in
  `fixtures.py` specify exact status/stdout/stderr, including directory
  stdin (EISDIR), /dev/full, bad UTF-8 after valid output, depth 64/65,
  malformed unselected members, duplicate and escaped names, CRLF,
  a split UTF-8 code point and an unterminated final row. The live pipe
  requires header **and first data row** while stdin is still open.
* For large valid records only, the independent Python JSON parser and CSV
  writer predict expected bytes. Digest, length, arguments, stderr and exit
  are frozen in `golden.json`; the driver rejects changed input or output.
  Ordinary 1, 8 and 64 MiB sets repeat the same 128-record, 64 KiB tile
  (512 bytes per line), followed by a distinct 51-byte unterminated record.
  Each of two other inputs puts a 4 MiB + 17-byte run of z inside a single
  string followed by 129 ordinary rows. One selects this string, one
  ignores it. These are deliberately outside the fixed-width comparison.
* A separate pass runs 67,108,915 bytes of input and verifies 27,488,305
  bytes of output under a 16 MiB process address-space ceiling
  (`prlimit --as`). Neither complete byte stream fits. This tests bounded
  processing on this workload, **not** constant memory for unlimited
  individual lines. No memory cap is applied to timed samples or long rows.

## Reproduce

Linux x64, Python 3.11+, taskset, prlimit, procfs and pinned Zig are needed.
Use three isolated verified compilers: `BASE` from 985e28dc, `D1` from
d4180c7c and `D2` from the integrated checkout (e.g. use
`python3 -B tools/seed/seed.py build --require-current --output build/seed`
in each checkout, then set variables to absolute compiler paths). From D2:

```sh
set -eu
mkdir -p build
D=$(mktemp -d "$PWD/build/yv-d2.XXXXXXXX")
export TMPDIR="$D"
git cat-file blob 2ec3f3e809ef222916f5acf88479efaceb5cf079 > "$D/old.yv"
python3 -B benchmarks/yv-d1/test_run.py -v
for ref in prev curr; do
  compiler="$D1"
  if [ "$ref" = curr ]; then compiler="$D2"; fi
  python3 -B benchmarks/yv-d1/run.py prepare "$D/$ref" \
    "$BASE" "$D/old.yv" "$compiler" examples/log-stats/main.yv
done
python3 -B benchmarks/yv-d2/same_source.py "$D/prev" "$D/curr" "$D/same"
"$D2" build examples/ndjson-to-csv/main.yv --release -o "$D/ndjson-to-csv"
python3 -B benchmarks/yv-d2/verify.py check "$D/ndjson-to-csv"

# Wait for all compiles to finish; run these one at a time.
python3 -B benchmarks/yv-d1/run.py measure "$D/curr" "$D/base.json" --pairs 6
python3 -B benchmarks/yv-d1/run.py measure "$D/same" "$D/d1.json" --pairs 6
python3 -B benchmarks/yv-d2/verify.py measure "$D/ndjson-to-csv" "$D/curr" "$D/scale.json"
```

The D1 runner uses two warmup pairs, six measured alternating AB/BA
pairs, and flags noisy runs rather than dropping outliers. The scaling
runner verifies the CLI again, takes one warmup per shape, then six
measured rounds alternating shape order. Both pin the child to the last
allowed CPU and use the same low-RSS C wait4 supervisor. Wall time covers
process start through exit, including reads and writes to regular files
(with normal page caching, no fsync); it excludes generation, compilation
and hashing. Reported RSS is the child high-water mark in KiB, not total
allocation or post-line retention. Measurements include all samples.
A concurrent build, more than 0.5 other busy CPU cores, or a timing MAD
above 10% of the median marks timing as noisy. No /proc observation can
guarantee a dedicated machine.

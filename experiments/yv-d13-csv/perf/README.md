# D13: CSV to NDJSON, offline Linux measurements

This is a first measurement of a new command, **not** a speedup comparison.
Only the native Yavo Release executable converts data. Python is for fixtures,
orchestration and checks. No fixture has to be downloaded or kept on disk.

## Replay from the repository root

Use Python 3.11+, cc, the bootstrapped D13 Linux x64 compiler next to its
successful receipt.json, and the pinned Zig under YAVO_HOME/toolchains.
Choose a writable, executable scratch parent with at least 4 GB free and
stop other builds while measuring. Set CPU to one allowed logical CPU;
the recorded run uses CPU 7.

```sh
B=experiments/yv-d13-csv/perf
TMPDIR="$SCRATCH" python3 -B "$B/fixtures.py" > "$SCRATCH/d13-golden.json"
cmp "$B/golden.json" "$SCRATCH/d13-golden.json"
python3 -B "$B/run.py" --root . --yavo "$YAVO" --zig "$ZIG" \
  --scratch "$SCRATCH" --cpu "$CPU" > "$SCRATCH/d13-linux-x64.json"
```

By default run.py builds examples/csv-to-ndjson/main.yv with yavo build
--release. To reuse the exact binary from functional validation, pass
`--release /path/to/csv-to-ndjson` alongside its sibling csv-to-ndjson.c
(emitted from the same checkout and relative source path using yavo emit-c).
The sibling C must match a fresh emission; check the executable digest
against the build record too. The runner verifies Zig and seed identities.

## Workload and interpretation

- The locked golden.json was generated independently, before running the
  converter. The 1/8/64 MiB inputs have 2,048/16,384/131,072 data records,
  five string columns, mixed quoted UTF-8, tabs, backslashes, doubled quotes,
  embedded CRLF/LF, empty fields and an unterminated final row. Every interior
  64 KiB boundary splits a record-ending CRLF. A strict Python csv reader and
  compact JSON encoder hash the expected output in header order, one row at
  a time. A mismatched digest, byte count, stderr or status fails the run.
- An exact 1 MiB raw record (including the quoted newline and doubled quote)
  must succeed. A later unclosed quote and an over-cap record must report the
  frozen zero-based byte offset, retain only earlier complete records and
  exit 3. On Linux /dev/full, verify write failure by status 1 and stderr;
  no output file is available to hash in that case.
- Each case gets one discarded warm-up, then five fresh serial processes on
  one CPU, no sample trimming. The small C wait4 meter records startup through
  exit, regular-file reads and writes included; not builds, generation,
  output hashing or fsync. All samples report wall ms, CPU ms and child peak
  RSS in KiB. P50, unscaled median absolute deviation and range are reported.
  Input throughput is MiB divided by median seconds. Warm-cache timings and
  kernel RSS accounting are host observations, not worst-case bounds. A
  separate 64 MiB run under a 16 MiB address-space limit checks streaming.
- Each case also runs once **outside timing** with D9's direct allocation
  counters in a private runtime header, compiled from the same emitted C.
  The census counts malloc, calloc and realloc calls including growth;
  requested bytes include each resize target, not resident or live bytes.
  It excludes libc-internal allocation and the OS page cache. Each growth
  site records [fresh, resize, requested]. Require fresh allocations and
  non-null frees to balance except for the single process-lifetime argv.
- The harness keeps only one input and output simultaneously, regenerates
  and checks all truths, checks free space and samples foreign compiler
  activity before timed runs. All generated data, counters and private caches
  live in the scratch area, not in production modules or the checkout.

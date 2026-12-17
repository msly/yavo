# D14 Linux file and pipe replay

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Run on an idle Linux/glibc x86-64 machine with Python 3.11+, procfs, cc and
two allowed CPUs. Use native Release executables built from D13 (da54d7d)
and D14, with a sibling `csv-to-ndjson.c` emitted from the same tree:

```sh
# In each checkout using that checkout's bootstrapped compiler and separate OUT:
"$YAVO" build examples/csv-to-ndjson/main.yv --release -o "$OUT/csv-to-ndjson"
"$YAVO" emit-c examples/csv-to-ndjson/main.yv -o "$OUT/csv-to-ndjson.c"

# In D14. OLD and NEW are the respective OUT directories; SCRATCH must be executable.
python3 -B experiments/yv-d14-stream/perf/run.py \
  --old "$OLD/csv-to-ndjson" --new "$NEW/csv-to-ndjson" \
  --cpu 7 --helper 6 --scratch "$SCRATCH" > "$SCRATCH/d14-raw.json"
```

The D13 Release and C emission are SHA-locked, as is D13's golden manifest.
The same strict independent CSV/NDJSON oracle regenerates the 1, 8, 64 MiB
inputs, with a CRLF split on every internal 64 KiB boundary. Each trial must
exit 0 with empty stderr, matching stdout size and SHA-256. We recheck input
identity and contents after each size. Scratch holds one input and one
regular-file output; over 3 GB plus 192 MiB and 150k spare inodes are required.

- Time three arms serially: D13 file, D14 file and `cat input.csv | csv-to-ndjson -`
  (a real OS pipe; no shell). One warmup each, then all six permutations of
  the arms, one fresh process per observation. A private copy of the existing
  low-RSS wait4 meter inherits stdin. Wall time starts before the converter
  fork and ends at exit, including blocked reads and regular-file writes,
  excluding fixture preparation, fsync and hashing. Cat runs on its own CPU,
  can prefill one pipe before the fork and is excluded from converter CPU/RSS.
  These are warm-cache observations, not cold-disk measurements. Summaries
  include median, unscaled median absolute deviation and range without trimming.
- **Kernel counts** (`proc`): separate uninstrumented run. Linux accounts
  waited-for children in /proc/self/io; sample immediately before and after
  reaping just the specified child, subtracting the one sampling read.
  syscr/syscw count process-wide read-like/write-like calls, including loader
  and runtime setup. The producer is reaped and reported separately.
- **Path counts** (`calls`): separate test-only LD_PRELOAD on the native CLI,
  never the producer, observing public libc calls matching input.csv or fd 0,
  plus writes to fd 1. This is **not** a whole-process syscall trace. D13
  acts as a positive control: N full 64 KiB chunks require N+1 successful
  opens/closes and N seeks. D14 must open/close the file exactly once, never
  seek, never open/close stdin, consume the exact byte count and reach EOF.
  Short reads vary with pipe scheduling so counts from independent runs need
  not coincide. The 64 MiB cases are also repeated at RLIMIT_AS=16 MiB with
  no preload. The memory limit affects the converter only.

# YV-D16: binary file and pipe replay

Test harness only. The measured application is the ordinary native Release
CLI. Use an idle Linux machine with Python 3.11+, cc, procfs, util-linux
prlimit and /usr/bin/cat; select two distinct CPUs allowed by affinity.
SCRATCH must be an existing executable directory on a disk with at least
3 GB plus 256 MiB spare and 150,032 free inodes. The harness uses one size
at a time and never modifies the compiler, CI meter or supplied binaries.

From the D16 checkout, after bootstrapping YAVO and before starting Core/Full:

```sh
set -eu
OUT=$(mktemp -d "$SCRATCH/d16-replay.XXXXXX")
PERF=experiments/yv-d16-base64/perf
python3 -B "$PERF/fixtures.py" > "$OUT/regenerated.json"
cmp "$PERF/golden.json" "$OUT/regenerated.json"
"$YAVO" build examples/base64/main.yv --release -o "$OUT/yavo-base64"
"$YAVO" emit-c examples/base64/main.yv -o "$OUT/yavo-base64.c"
python3 -B "$PERF/run.py" --release "$OUT/yavo-base64" --emission "$OUT/yavo-base64.c" \
  --cpu 7 --helper 6 --scratch "$OUT" --journal "$OUT/progress.jsonl" > "$OUT/raw.json"
```

- The SHA-locked manifest predates candidate measurements. Each binary starts
  with all 256 byte values, then deterministic SHAKE256 output with a fresh
  offset seed every 192 KiB. CPython's standard and URL-safe codecs operate
  on 3-byte-aligned nonfinal blocks. The unpadded controls strip only trailing
  equals signs. Sizes refer to decoded binary bytes. Every trial checks size
  and SHA-256, all exit statuses and both native stages' empty stderr. File
  decode reads the independent oracle's encoding, not the application's.
- File arms read a named file and redirect stdout to a regular file. The
  pipe arm connects `cat input.bin | yavo-base64 encode - | yavo-base64 decode -`
  with real kernel pipes, applying the same flags before each dash. The
  encoder and decoder run on different CPUs; cat uses other available CPUs
  if possible and may prefill a pipe. Single-file arms use the first CPU.
  Input and output are warm-cache I/O, without fsync. The wall interval is
  from just before the first native fork to the last native exit, including
  blocked reads and writes; it excludes cat startup, generation and hashing.
- A private copy of the existing C wait4 meter inherits pipe descriptors and
  records CLOCK_MONOTONIC start times. RSS is the kernel-reported high-water
  mark in KiB **per native process**; the two pipeline peaks are not added
  or presented as simultaneous RSS. A low value is subject to kernel accounting
  granularity. A separate 64 MiB control for each mode and arm caps each
  native process at 16 MiB virtual address space; these controls do not count
  toward timing.
- Standard padded and URL-safe unpadded each have one warmup and all six
  permutations of encode, decode and pipe, no outlier trimming. Raw samples,
  P50, unscaled median absolute deviation and range are in the JSON output.
  The optional fresh journal includes warmups and controls. Throughput is
  computed from P50 wall time: binary_mib_s always counts decoded payload;
  input_mib_s counts actual input bytes (larger for file decode). Standard
  unpadded and URL-safe padded are correctness controls, not timing claims.
  Concurrent compiler processes at sample boundaries abort the replay.

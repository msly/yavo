# D15: one-open search versus D14

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Linux/glibc, Python 3.11+, procfs and cc. Use the same machine, locked Zig,
relative source layout and Release flags. In each checkout (07df30b and the
candidate) build using the corresponding bootstrapped compiler with separate
output directories. Do not run a build or acceptance suite during timing.

```sh
"$YAVO" build examples/yv-search/main.yv --release -o "$OUT/yv-search"
"$YAVO" emit-c examples/yv-search/main.yv -o "$OUT/yv-search.c"

# Run from D15. Choose available CPUs; the first is also used for serial.
python3 -B experiments/yv-d15-search/perf/run.py \
  --old "$OLD/yv-search" --new "$NEW/yv-search" \
  --scratch "$SCRATCH" --cpus 7 4 5 6 8 > "$SCRATCH/search-raw.json"
```

The scratch directory must be executable with no spaces in its absolute path
(LD_PRELOAD). The runner checks for 3 GiB plus 96 MiB free and 150k free
inodes, plus a further 5k inodes before generating each shape. Only its own temporary fixtures and helper tools are removed. Add
`--controls` to omit all timed runs.

## Frozen workloads and checks

* D3's unchanged golden manifest and independent Python oracle: the same
  32 MiB stream, once as `large.log`, once as 4096 × 8 KiB in `tree`.
  Literal Unicode pattern, CRLF/LF, final line without LF, 1796 matching
  lines. A single large file gives the j4 scheduler one job, not four.
* D4's dense subset `burst`: 67 files, 8576 matching lines (100%).
  Input path/size/content hashes and D4's original row/count output digests
  are locked, with reverse creation order and sorted expected output.
* Check both modes and both job counts on all inputs. The serial CLI omits
  the jobs option; the parallel CLI uses `--jobs 4`. Verify empty stderr,
  status 0, stdout size and SHA-256 every run. Verify input tree hashes
  before and after each shape and both executables and emissions across
  the experiment. There is no scheduler variant or production dependency.

## Observations and limits

The native wait4 meter starts a fresh child, writes to regular files outside
the input tree and excludes corpus setup, hashing and fsync. Record one warmup
per arm, then eight adjacent old/new pairs per case, alternating AB/BA and
reversing the case order each block. No trimming. Report wall ms and child
peak RSS KiB as medians, unscaled MAD and range; also report per-pair wall
deltas, wins and the percent change between medians (negative is faster).
These are warm page-cache observations, not a disk or network benchmark.
The runner refuses an observed competing build at each timed boundary;
flag dispersion (MAD above 10%), missing RSS and the D1 estimate of over
0.5 extra busy/stolen cores. Flags preclude a confident speedup claim.
Flag any median regression above 5% for review, especially on the tree.
Don't select replacement samples or treat fewer opens as proof of lower wall time.

Two separate **untimed** controls per arm/case, never in the timing process:

* D14's Linux waited-child `/proc/self/io` delta (corrected for the sampling
  read) counts process-wide read/write-like calls including startup.
* A test-only interposer tracks successful opens/closes and public libc
  fstat/lseek/read calls for the exact regular-file fixture paths, not
  directory handles, hidden libc/loader calls or whole-system syscalls.
  A mutex protects fd reuse and per-path accounting under parallelism.
  These inputs never split a scalar at a 64 KiB block boundary. D14 must open
  each file once per data block plus once for EOF, seeking each time after
  the first. D15 must open each file once and never seek. Verify unique
  paths, per-file maximum, total bytes, EOF, no outstanding inputs and at
  most one live input per worker. Peak concurrency can vary by scheduling.

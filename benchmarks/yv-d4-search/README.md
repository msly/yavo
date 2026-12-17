# YV-D4: ordered search, Linux x86-64

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

## Decision rule (set before seeing candidate performance)

Keep the serial default regardless of the result. Evaluate at most two
candidates. Do not change the two D3 shapes, oracle, job counts or take
selected replacement samples. The [D3 manifest](../yv-d3/golden.json)
has SHA-256 c7a0ec46f46e3652582a96844eca52fb5d096807de7e12fab81a0d2afcf0fd75.
Each shape has 33,554,432 identical input bytes and 1,796 matching lines.
Check stdout length and digest, stderr and exit on **every** invocation.

* Rebuild old (110d622) and new with the **same** fixed-point compiler, Zig
  0.17.1, relative source layout, native `--release` flags and host. For
  provenance, also replay the actual D3 server binary `0e512680…` on this
  host as an extra control. Do not substitute the old server's historical
  wall times or compare a server build against a cloud build for the gate.
* Use D3's unchanged Linux wait4 meter, warm page cache, regular file sink.
  Run 2 warm-up blocks and 8 measured blocks per shape. Interleave jobs 1
  and 4 and all builds, reversing each block's order in the next. Keep all
  raw samples. Compare new against rebuilt old at the **same** job count.
* Require a median wall reduction of at least 10% on the 4,096 × 8 KiB
  tree at 4 jobs and wins in at least 7/8 paired blocks. Reject a median
  regression over 5% at 1 job (either shape) or 4 jobs (single file).
  Report peak child RSS and wall dispersion. Keep D1 noise flags: concurrent
  build, estimated background CPU or steal over 0.5 cores, unavailable RSS,
  or wall MAD over 10% of the median. Flagged comparisons are inconclusive,
  not a demonstrated win. Any failed correctness or shutdown test vetoes
  promotion. Do not spend another iteration solely to remove a noise flag.
* Keep profiling separate. Count libc calls with D3's original interposer,
  and separately time imported pthread mutex-lock and condition-wait calls.
  Neither is the elapsed-time experiment. Summed call durations include
  instrumentation, scheduling, uncontended calls and overlapping threads;
  they are not kernel wait time and cannot explain a fraction of wall time.

## Reproduction

From a D4 worktree containing this benchmark and the original 110d622
history, recompute the summaries and verify the saved orders, harness hashes,
preflight counts and decisions **without running any new samples**:

~~~sh
python3 -B benchmarks/yv-d4-search/review.py
~~~

For a fresh run, use a non-root Linux/glibc x86-64 host, Python 3.11+, cc,
prlimit, a D3 fixed-point compiler, and the pinned Zig in YAVO_HOME. Use a
new directory per experiment. The third arm requires the archived server
binary, not a renamed local rebuild. Trial commits must be available locally;
the benchmark does not fetch anything. For example:

~~~sh
B=benchmarks/yv-d4-search
D=build/search-replay-1
python3 -B "$B/compare.py" prepare "$D" --candidate 3e7626fd3d97927063a95f0a61a168c6b77ce2c5 \
    --compiler "$D3_COMPILER" --original "$D3_SEARCH_RELEASE"
python3 -B "$B/compare.py" check "$D"
# Wait for builds and competing jobs to finish first.
python3 -B "$B/compare.py" bench "$D"
python3 -B "$B/compare.py" profile "$D"
python3 -B "$B/review.py" "$D"
~~~

For the second configuration use a fresh D and
`--candidate 71079800e5d8fb120edc1737d85ac11c6f8129ef`. Without the archived
binary, exercise any checkout against D3's frozen acceptance oracle directly:

~~~sh
mkdir -p build/search-smoke
"$D3_COMPILER" build examples/yv-search/main.yv --release -o build/search-smoke/search
python3 -B benchmarks/yv-d3/verify.py check build/search-smoke/search --limited
~~~

### What the tests cover

The unchanged D3 verifier runs 117 comparisons for each binary, including
resource limits, immediate and delayed EPIPE, /dev/full, symlinks, denied
files and UTF-8 errors. The [additional oracle](stress-golden.json) covers
40 more runs for jobs 1/2/4/16: a 67-file all-hit burst with tail batch,
a sustained slow drain, closing after nine files and seven bytes, an exact
8 MiB record ending in CRLF, and six ordered binary, UTF-8, oversize or
permission errors among successful files. A complete row before a later
chunk's error is preserved, but a failed file contributes no count. Three
repetitions each of late pipe closure and ordered count errors exercise
slot reuse. The per-process 30 s watchdog checks bounded completion for
these inputs; passing it is not a proof against all possible deadlocks.

The clock probe counts entry-to-return time (CLOCK_MONOTONIC) on glibc's
dynamic pthread_mutex_lock and pthread_cond_wait symbols. It records the
main thread separately; summed time includes all workers. A condition wait
can include idle work-queue time, backpressure or reacquisition, and the
probe cannot distinguish these directly. The [D3 call counter](../yv-d3/results/count.c)
is unchanged. Both probe series use independent executions, so their event
counts need not coincide. Memory is wait4 ru_maxrss for one search process;
it is neither a live-allocation count nor a worst-case bound for dense,
long-line data.

## Results

Linux 6.18.64 x86-64, glibc 2.41, AMD EPYC 9V74, allowed CPUs 0–8.
The cloud fixed point `d929d661…` and Zig `58959f01…` produced the same
`110d622` Release binary `3ad11940…` in both independent preparations.
It is **not** byte-identical to the original server binary: the two ELFs
have different embedded paths and startup object metadata. The original
was measured on this host alongside the comparison, not used as the
denominator. The serial scanner and matcher sources are unchanged; timing
differences for jobs 1 cannot be attributed to parallel batching.

Wall ms as median ± MAD [min, max], old → candidate. The ± quantity is
dispersion, not a confidence interval. RSS is in KiB.

| Trial | Input | Jobs | Old | Candidate | Paired wins |
| --- | --- | ---: | --- | --- | ---: |
| [1](trial1/bench.json) | Single file | 1 | 34.64 ± 3.94 [29.51, 42.44] | 21.86 ± 1.73 [18.72, 26.77] | 8/8 |
| 1 | Single file | 4 | 61.38 ± 9.87 [46.26, 76.08] | 42.43 ± 2.69 [37.81, 47.38] | 8/8 |
| 1 | Tree | 1 | 53.03 ± 5.52 [46.05, 97.49] | 39.78 ± 1.29 [38.11, 43.64] | 8/8 |
| 1 | Tree | 4 | 65.28 ± 5.92 [54.90, 166.02] | 68.61 ± 5.77 [55.31, 75.32] | 4/8 |
| [2](trial2/bench.json) | Single file | 1 | 31.57 ± 1.40 [29.05, 39.72] | 20.39 ± 0.80 [18.63, 21.79] | 8/8 |
| 2 | Single file | 4 | 50.78 ± 1.58 [47.95, 62.28] | 25.73 ± 2.33 [22.50, 36.74] | 8/8 |
| 2 | Tree | 1 | 50.50 ± 1.64 [46.93, 60.13] | 40.00 ± 1.31 [37.17, 43.85] | 8/8 |
| 2 | Tree | 4 | 63.21 ± 2.49 [60.36, 71.86] | 29.13 ± 1.44 [25.19, 34.68] | 8/8 |

All 192 measured peaks, including the original server controls, registered
768 KiB. This meter did not resolve a memory difference. The original's
tree job-1/job-4 medians were 48.40/61.82 and 48.70/70.70 ms. No concurrent
build was observed. Both trials passed [117+40](trial1/check.json) exact
checks [per build](trial2/check.json) and all 240 wall invocations including
warm-ups. The small-file oracle has at most one hit per file. Do not
extrapolate the timing or RSS to dense hits or 8 MiB lines.

### Small files, four jobs, why batching alone was insufficient

Medians from separate runs; event counts use three call-counter executions,
elapsed times use eight clock-probe executions. Voluntary context switches
come from wait4 in the eight uninstrumented measurements.

| Trial, build | Mutex init | Mutex lock | Cond wait | Summed lock ms | Summed cond ms | Main cond ms | Voluntary switches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [1, old](trial1/profile.json) | 8193 | 29970 | 6261 | 28.751 | 183.084 | 6.665 | 9069.5 |
| 1, 3e7626f | 10 | 12562 | 2789 | 0.505 | 221.258 | 32.206 | 3054.5 |
| [2, old](trial2/profile.json) | 8193 | 29970 | 6025 | 32.428 | 174.112 | 4.926 | 8924.5 |
| 2, 7107980 | 10 | 12562 | 1200 | 0.982 | 59.209 | 1.670 | 1721 |

**Do not promote either candidate.** Trial 1 grouped eight paths per job and
reused one-row slots. Mutex setup and lock time fell, but the coordinator
spent more time inside condition waits, and the tree job-4 wall median rose
5.10%. The data are consistent with a bottleneck moving to ordered output:
an eight-file group has multiple hits plus a completion marker, while the
slot holds only one row. The counts do not identify the precise wait site.

Trial 2 changed only the row capacity to min(4, floor(16 / jobs)), retaining
a bound of 16 queued rows but raising the job-4 limit from 4 to 16.
The tree job-4 median fell 53.91% with 8/8 wins, and neither four-job arm
hit the noise guard. However, old job-1 exceeded the 0.5-core background
guard in single-file block 5 (1.199) and tree block 2 (0.596). This leaves
the prespecified serial no-regression check inconclusive. Trial 1 also had
background and dispersion flags. Retain both reports and the D3 default,
without a third attempt, replacement samples or post-hoc threshold changes.

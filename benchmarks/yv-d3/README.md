# YV-D3: bounded recursive search, Linux

Use the same native Release binary for both arms. From the checkout root, as
a non-root user on Linux x86-64 with Python 3.11+, the project-pinned Zig and
an integrated D3 compiler:

~~~sh
mkdir -p build/yv-d3
D=build/yv-d3
B=benchmarks/yv-d3
yavo build examples/yv-search/main.yv --release -o "$D/yv-search"
zig cc -std=c17 -O2 -target x86_64-linux-musl tools/ci/perf_wait4.c -o "$D/meter"
python3 -B "$B/fixtures.py" | cmp "$B/golden.json" -
python3 -B "$B/verify.py" check "$D/yv-search" --limited -o "$D/check.json"
# Stop concurrent builds before measuring. Report paths must not exist.
python3 -B "$B/verify.py" bench "$D/yv-search" --meter "$D/meter" -o "$D/bench.json"
~~~

## Before timing

The independent Python oracle in [fixtures.py](fixtures.py) and its
[manifest](golden.json) were frozen before exercising the CLI. Matching uses
Python UTF-8 decoding and substring membership, not a regex or another
implementation of the Yavo application. Files are listed in prescribed DFS
order; the harness deliberately creates some fixtures in reverse order.
The two measured shapes contain **the same 33,554,432 bytes**, split only
between records: one file or 128 directories with 32 files of 8 KiB each.
Both contain 131,072 lines, mixed LF/CRLF, no final newline and 1,796 lines
matching the literal `雨.*[9]`. Distinct expected path prefixes, line numbers,
counts and output hashes are pinned independently. Files are regenerated
under build/yv-d3 and removed on exit, never read from a network service.

The 59 small scenarios expand to 105 invocations including CLI errors, 0/1/2
status, UTF-8 split across 64 KiB, binary NUL, overlong and exact-limit lines,
bare CR, symlinks and cycles, FIFO, hidden entries, permissions, denied
directories, a delayed reader, a broken pipe before writing or after exactly
4 KiB, and /dev/full. A delayed reader tests ordered output over 2 MiB with
a slow leading file, a binary error and later hits, using 1/2/4/16 jobs.
A 30 s per-process timeout bounds shutdown checks; these are finite tests,
not a deadlock-freedom proof. Eight additional comparisons cover both output
modes and shapes at 1 and 4 jobs.

With --limited, four extra row-mode probes run under prlimit: 24 MiB address
space, 2 MiB stack (including default worker stacks on glibc), 32 file
descriptors. These caps only test the fixed 256-byte records, **not** the
8 MiB edge cases or sanitizer builds. Omit the flag for instrumented builds.

## Pairing

The D1 observer and unmodified Linux C wait4 meter measure process startup to
exit including directory enumeration, reading, formatting, and writes to a
regular file, excluding corpus generation, output hashing and the Python
parent's RSS. For each shape, compare serial (before = --jobs 1) and parallel
(after = --jobs 4) row output. Both use the same host and allowed CPUs. Warm
page cache: two warm-up pairs, then six measured pairs alternating AB/BA.
Every invocation checks stdout length + SHA-256, exact stderr and status.
The input tree digest, binary and meter are rechecked. There is no trimming.

Report wall-time median, range, MAD and child peak RSS median/range for each
arm. The D1 noise flags apply to measured samples: outside build, >0.5 other
busy cores, unavailable RSS or timing MAD >10% of median. If flagged, retain
the full report and at most one full retry under a new name, not selective
sample replacements. A single large file has no file-level parallelism;
extra workers can only add overhead there. These are not cold-disk timings.

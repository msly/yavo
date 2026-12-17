# YV-D1: paired Release log-stats experiment

This tests the **same command and output contract**, not a whole-language
speed claim. The before source is the first working Yavo log CLI
(`fd47ab9fb3d73bfac250eb9071b7e862398b6951:examples/log-stats/main.yv`,
SHA checked at preparation). Build that arm with the unchanged compiler for
`985e28dcf6b1dc53277de95e7d7e3cdd9abdba2d`. Build the after arm with the
integrated compiler and CLI. The report records compiler, input, source, Zig,
meter, runner and executable SHA-256 identities. Use a known baseline compiler
from the package or verified seed; a compiler hash by itself does not prove
its checkout. Runtime measurements exclude generation, compilation and
correctness checks. No Rust or external processing of the application's data
is used in the timed path.

## Frozen input and truth

The checked-in `golden.json` is literal ground truth, written independently
of log-stats. There is no update mode. All 19 cases check **exit status and
exact stdout and stderr**. The generator has no randomness or external input.
Its timed file repeats a manually labelled 16-row tile 65,536 times (3 DEBUG,
4 INFO, 2 WARN, 4 ERROR, 3 malformed per tile), then adds one WARN row with
4 MiB + 17 payload bytes and one unterminated INFO row. Thus 1,048,578 rows,
46,792,759 bytes. The explicit long row makes small-process RSS easier to
measure; these peaks include the program's worst line, not merely a typical
short line. Neither the measured percentage nor RSS describes every workload.

Validation includes empty stdin, bare CR at EOF, CRLF (including a delimiter
across a 4096-byte boundary), no final newline, UTF-8 spanning a 64 KiB
boundary, blank lines, NUL, malformed/truncated UTF-8, long and invalid rows,
a real Linux directory descriptor read failure, `--help`, argument mistakes
and `--strict -` (exit 3 for malformed records; read errors take priority).
The benchmark always uses `log-stats -` with the same read-only file on stdin.

## Commands from the repository root

Linux, Python 3.11+, taskset, /proc and the locked Zig installation are
required for timing. Set BASE_YAVO and NEW_YAVO to absolute compiler paths.
Preparation creates a fresh directory; run measurement later on the same
machine, after concurrent build/test jobs have finished.

```sh
python3 -B benchmarks/yv-d1/test_run.py -v
python3 -B benchmarks/yv-d1/run.py check /path/to/release/log-stats
mkdir -p build
D=$(mktemp -d "$PWD/build/d1bench.XXXXXXXX")
# Use the source blob, so replay also works after a cherry-pick.
git cat-file blob 2ec3f3e809ef222916f5acf88479efaceb5cf079 > "$D/before.yv"
python3 -B benchmarks/yv-d1/run.py prepare "$D/pair" \
    "$BASE_YAVO" "$D/before.yv" "$NEW_YAVO" examples/log-stats/main.yv
python3 -B benchmarks/yv-d1/run.py measure "$D/pair" "$D/results.json" --pairs 6
```

Use a new output filename for every rerun. The default test CPU is the last
allowed CPU; pass `--cpu N` to choose another. Both executables use the same
`build main.yv -o log-stats --release` path. The existing Linux C supervisor
`tools/ci/perf_wait4.c` is compiled in the preparation directory with a
single input change (`dup(STDIN_FILENO)` in place of opening /dev/null).
This avoids inheriting Python's RSS floor. CLOCK_MONOTONIC spans fork through
wait4, including application startup, reads, aggregation, output and teardown.
RSS is per-child Linux ru_maxrss in KiB, **not** allocation count.

Two warmup pairs (A/B then B/A) precede six alternating measured pairs by
default (minimum five). Each run must match the frozen oracle. Records retain
raw pairs, load averages, median, min/max, MAD, population standard deviation,
elapsed reduction and speedup. No samples are trimmed. The runner refuses an
active build at startup; a detected overlapping build, more than 0.5 other
busy CPU cores during any measured trial (aggregate busy + stolen ticks less
child CPU, after two ticks of quantization allowance), missing RSS or MAD
above 10% of either arm's median makes the comparison inconclusive. These
controls are best-effort, not a dedicated VM guarantee. An incomplete run,
including any wrong output, is an error and is not a paired result.

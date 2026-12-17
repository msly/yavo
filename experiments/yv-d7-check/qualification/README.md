# Replaying the D7 acceptance gate

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Read [the frozen protocol](PROTOCOL.md) first. Both large and small positive
samples are existing, byte-unchanged D6 programs. The test runner is not part of
any timed process; each timed process is the actual `yavo check`. No program
imports a copy of the standard library. An old source tree is never used as a
stand-in for old compiler code: the D5 **source** anchor is measured with the
**D6 compiler**, just as in the D6 before/after experiment.

Prepare clean local worktrees for D5 (`75bac541d20c4cfdadace989a12179d9b5e7ca6d`)
and D6 (`a146b90cb7717eeaf2361bf718f47f9e04bbccea`). Use exact D6 baseline
executable SHA256 `ca5c1c624aaacfa33a736adcc839175d5d4a44eab1db855a42b65fb3e764153f`
and the candidate executable, each from its own seed fixed-point output.
The D6 compiler is not an old installation of a `yavo` tag. If rebuilding,
use the pinned Linux x86-64 Zig 0.17.1 and `python3 -B tools/seed/seed.py build
--require-current --output <new-dir>` at the appropriate updated seed revision.
Keep a 3 GB free-space margin. No target requires a Full suite or network
download; the HTTP example is confined to its own loopback server.

From the tree containing this gate, run the following on Linux with Python
3, a host C compiler and a temporary directory that allows execution:

```sh
set -eu
: "${D5:?source}" "${D6:?source}" "${BASE:?D6 executable}" "${NEW:?candidate executable}"
Q=experiments/yv-d7-check/qualification
python3 -B "$Q/verify.py" "$BASE" "$D5" "$D6"
python3 -B "$Q/verify.py" "$NEW" "$D5" "$D6"
# Do not overlap this next command with compiles, acceptance suites or profiling.
python3 -B "$Q/measure.py" "$BASE" "$NEW" "$D5" "$D6" --cpu 2 > measurements.json
```

Change the CPU to an allowed logical CPU when necessary. `verify.py` checks
ordinary text diagnostics and JSON output as distinct full-byte digests.
It probes the original success cases, then injects errors into temporary
copies of local files (including a transitive import), checks primary
file/byte/line/column, and rechecks after restoring the file. The reference
`frozen.json` was made only once by passing `--freeze` to the baseline;
never regenerate it to accommodate a changed candidate. An emitted C digest
is compared for each valid target, including the entire original D6 compiler
as an input (29 source files, 1,105,528 B). The three applications' emitted C
is compiled with host cc -O1 and YV_ALLOC_CHECK; their own suites and the D6
argv freeze are rerun. The latter checks 234 exact cases and 8 timed children
with only the validated elapsed_ms digits normalized. The compiler sample
is checked and lowered but not rebuilt during this gate.

`measure.py` records microseconds, each arm's round means, the actual order,
load averages and every outlier. A ratio of paired blocks is not the ratio
of the two unpaired median times. The script returns successful **execution**
even if the candidate misses the gate: check the top-level `timing_gate`
boolean as well as exact semantic parity. The launch cost includes the Python
parent's spawn and wait; these are not internal type-checking-only timings.

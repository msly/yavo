# D7 attribution probe: the D6 migration, not the D7 candidate

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Compare the original D5 and D6 command sources using **one** D6 compiler.
The ordinary D6 imports are compiled into the pinned seed. No text edits or
alternate user-module import paths, no persistent server, no "check minus
emit-c" inference. Run on Linux with a local, trusted, pinned Zig 0.17.1.
The D6 tree and compiler are intentional here even after a new compiler
lands. Do not run performance samples alongside a build.

```sh
# Set absolute D5 (75bac54), D6 (a146b90), Y6 (D6 stock compiler),
# ZIG, and P (this experiment directory) before running.
set -eu
B=$(mktemp -d)
export TMPDIR="$B" ZIG_GLOBAL_CACHE_DIR="$B/g" ZIG_LOCAL_CACHE_DIR="$B/l"
python3 -B "$P/instrument.py" "$D6/selfhost/seed/yavo-selfhost.c" "$B/prof.c"
"$ZIG" cc -std=c17 -fno-strict-aliasing -DYV_ALLOC_CHECK -O2 -s -mcpu=baseline \
    -I "$D6/compiler/runtime" "$B/prof.c" -o "$B/prof"
python3 -B "$P/measure.py" "$Y6" "$B/prof" "$D5" "$D6" --cpu 2 > "$B/results.json"
```

Choose an allowed CPU. The script alternates D5/D6 and D6/D5 order after
three warm-ups; each arm launches three fresh processes. Stock wall time is
measured by the parent through subprocess completion (including PIPE capture).
Stock `--version` is a **proxy** for process startup and shutdown, not an
exact subtraction: it includes dispatch and printing and does not touch source.
The instrumented seed is a disposable copy. CLOCK_MONOTONIC timers are inserted
only at version-locked observation points; no production source/seed patches.
Internal durations include instrumentation and scheduling noise; use paired
deltas and MAD for trends, not claims to microsecond precision.

## Field definitions

Raw times are ns. Each summary reports median and MAD in µs; counts are plain
integers. After the two stock controls, `command` spans the instrumented main
command, excluding OS spawn, C runtime initialization, report I/O and shutdown.
This is a non-overlapping decomposition of that command per observation:

- `root_read`, `dependency_reads`, `std_read`: filesystem source reads and
  compiled-in module materialization. `import_bookkeeping` is the rest of
  loadProgram, less lexer/parser: includes resolving keys, symlink checks,
  traversing the import graph, temporary strings and cleanup.
- `lex`: entry plus dependency lexIntoMode; `parser`: parseFile + finishParse.
- `type_registry`: standalone types.collect and types.finishConcreteTypes.
  `checking_setup`: remaining declaration/entry/protocol and interface checks,
  instance registration and generation setup.
- `checked_bodies_and_emit`: body loop including parameter binding, local
  type/borrow/inout checks, inference, generic discovery and C string construction.
  `nested_emitBlock` is an overlapping drill-down, not another phase.
  Yavo checks while lowering, so **it is invalid to label this bucket as
  either all type checking or all C emission**.
- `final_C_layout_and_emit`: remaining layout, helper/adapter declarations,
  source table, assembly of final C and generator teardown. May also validate
  final layouts; this is not a suggestion to omit the phase.
- `other_command`: residual including dispatch, source identities and cleanup.

The median of per-pair deltas need not equal the difference between medians.
Instrumentation perturbs the command and captures no machine-wide attribution.
The comparison evaluates the migration as a whole, including both the extra
library code and removed CLI boilerplate, not a pure marginal import tax.

## Linux x86-64 snapshot

[24 pairs per app, CPU 2; all observations and hashes](linux-x64.json).
One D6 compiler in both arms. Observed function-body counts grew 25→30
(search) and 29→33 (batch); each app imports one more embedded module.
D5→D6 medians below are **paired differences** (MAD), in µs:

| Operation | yv-search | process-batch |
| --- | ---: | ---: |
| Stock --version process proxy | −9.6 (118.6) | −5.7 (199.9) |
| Stock check end to end | +115.7 (321.6) | +99.8 (283.4) |
| Embedded module reads | +1.1 (0.5) | +0.6 (0.4) |
| Lex | +60.0 (55.9) | +21.4 (58.0) |
| Parse and finishParse | +45.2 (111.9) | +5.7 (80.3) |
| Standalone type registry | +5.2 (6.2) | +5.6 (7.6) |
| Declaration/interface setup | +2.5 (0.7) | +3.5 (1.0) |
| Body checking plus interleaved C | +139.8 (181.0) | +163.9 (231.7) |
| Final C/layout phase | +11.2 (25.5) | +4.8 (36.4) |

The D6 median instrumented command spent 1.617/2.553 ms in checked body
generation and 0.891/1.200 ms in lexing plus parsing (sums of medians).
The embedded lookup itself took only 4.6/2.9 µs total. Look at work done on
the extra functions before optimizing source lookup. This is a mechanism
hypothesis, **not** proof of a stable regression in each arm. For example,
stock batch wall medians 5.079→5.044 ms move in the opposite direction to
the median paired delta. Single-process dispersion here is large; use the
separate blocked stock benchmark, not these instrumented observations, for
promotion decisions. No timings are compared against the instrumented binary
as a speedup baseline.

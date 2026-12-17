# Paired Linux observations: native D11 vs D12 formatter

From the checkout containing these scripts, pass two official seed output
executables, each next to its successful `receipt.json`, and the same locked
Zig under `<YAVO_HOME>/toolchains/zig-x86_64-linux-0.17.1/zig`. Choose an
available logical CPU and a scratch parent with sufficient free space.

```sh
python3 -B experiments/yv-d12-fmt/perf/paired.py --d11 "$D11" --d12 "$D12" \
    --zig "$ZIG" --cpu 7 --scratch "$SCRATCH" > paired-linux-x64.json
```

Both seed-stage flags, the Zig digest and binary hashes are checked against
their receipts; the report identifies a non-original D11 reconstruction.
This uses the D11 formatter input generator and Linux C wait4 meter directly.
Preflight freezes the input bytes, argv, status, exact stdout and stderr
against the D11 reference and a combined manifest digest. Original and
formatted generated inputs also pass ordinary D11 `check`. The four D11
inputs (std/json, selfhost/codegen, generated-1024 and generated-8192)
are unchanged. Generated-16384 is a 2,097,166-byte extension with the same
128-byte assertions. The 1 MiB generated original already has canonical
format, so there is a separate stdout case with an indentation change.

Single-file measurements separate stdout, --check clean/different and
syntax errors. Batch --check uses distinct files (odd positions changed;
even positions clean) at 1/8/32 files of ~128 KiB, plus 1/8 files of ~1 MiB.
The CLI must return 3 and name only the changed files in order. The harness
also checks the source hashes, inode, timestamps and all statuses and output
bytes through warm and measured runs. Two non-fmt controls are regular check
on the 128 KiB input and check / Release build of examples/log-stats/main.yv.
Every build has a fresh output and disabled Yavo cache; the private Zig cache
is shared by both arms. The built program is run and its output verified
outside each timed interval. Its digest sets are reported separately.

After two discarded warm-up pairs, each workload runs eight adjacent pairs
in alternating AB/BA order. Every invocation starts a fresh process on the
same CPU. The meter includes startup and regular-file output but not Python
setup or comparisons. Raw rows give wall time, per-process wait4 peak KiB,
CPU time, major faults and involuntary switches. Build peak can reflect Zig;
it is not the sum of concurrent RSS. Statistics are P50, unscaled MAD and
range. Paired reduction is 100 × (1 − D12/D11); max reduction compares the
largest retained observations. All samples are retained, including outliers.
The foreign-build guard samples between pairs, not continuously. Results are
local warm-cache observations, not an upper memory bound or a CI guarantee.

## Separate ordinary-check follow-up

The first eight pairs of plain check on generated-1024 had a negative
median paired reduction (−10.4%, three pairs faster). The first report
is preserved in full. With the original compiler executables, receipts and
meter on the same CPU, this additional **separate** run retains all 32
AB/BA pairs for each of the two check inputs. It verifies those inputs
and outputs against the first report. It neither replaces that report
nor takes a fastest-of-two result.

```sh
python3 -B experiments/yv-d12-fmt/perf/check_control.py "$D11" "$D12" "$SCRATCH" > followup.json
```

The larger control had a 2.38% median paired reduction (22/32 pairs faster)
and log-stats 0.11% (16/32). Ordinary peak RSS rose 4 KiB in each control.
These do not reproduce a stable ordinary check slowdown, but they are not
proof of zero cost on all programs. The small log-stats case has substantial
startup noise. The paired percentage median is not a ratio of two medians.

# Local Linux x64, integrated YV-D2 6637040c

No network, CI or publication evidence. The [parent instructions](../README.md)
explain the oracles, commands, ordering, meter, and noise criteria. D2's
Release CLI was built from the integrated public API with the byte-identical
stage 1 and final compiler (SHA-256 `1b21bf0beb422b5bd2acf502da97c8e78be3698853554a8109ac9b28ee9aff2e`).
The fixture lock `4d4ccc8b994b2c85f9bfa4c95365dcf62eae4f8ca59db771076e50890474a53c`
preceded any CLI probes from this harness. The two prior Release log-stats
binaries match their D1 report hashes; no D1 files were changed.

## NDJSON → CSV

40/40 direct CLI checks, 5/5 scale checks, and a separate 16 MiB RLIMIT_AS
pass. With 131,073 input rows, 67,108,915 input bytes produced exactly
27,488,305 output bytes (SHA-256 `51bebb31e3b64d701e6f90c9988d8d12ffc72586c855aa941144c239550f5341`).
All 5 warmups and 30 timed executions matched the corresponding output
length, SHA, exit code and empty stderr. See [scale.json](scale.json).

| Shape | Wall median [min, max] ms | MAD ms | Child peak RSS median [min, max] KiB |
| --- | ---: | ---: | ---: |
| 1 MiB + tail | 15.72 [12.36, 18.44] | 1.15 | 1526 [1508, 1616] |
| 8 MiB + tail | 110.99 [102.57, 126.48] | 8.02 | 1532 [1504, 1620] |
| 64 MiB + tail | 848.99 [816.15, 910.48] | 19.22 | 1566 [1528, 1624] |
| Long selected | 48.31 [42.66, 56.04] | 4.22 | 13758 [13736, 15212] |
| Long unselected | 15.85 [14.59, 19.69] | 1.02 | 5730 [5688, 5784] |

One 64 MiB timing exceeded the 0.5 other busy CPU threshold (0.523);
that timing series is descriptive only. No concurrent builds detected.
No speedup claim for this new application. On the fixed-size records,
the 64-fold input increase added only 40 KiB to median peak RSS. A long
selected field raises peak substantially, as distinct from processing
many small rows. A cap result on the latter is not a cap on the former.

## Frozen log-stats replay

The original [base](base.json) and [D1](d1.json) blocks were both flagged
inconclusive for other CPU activity; both remain here. We repeated each
complete six-pair block exactly once, without trimming samples. Both repeats
passed the frozen noise gate and each arm passed 19/19 correctness probes.
CPU 3, same 46,792,759-byte synthetic input, same low-footprint wait4 meter.

| Comparison | Before → after median ms | Wall ranges ms | MAD ms | Median peak KiB |
| --- | ---: | ---: | ---: | ---: |
| [985e28dc + early CLI → D2](base-retry.json) | 188.359 → 88.527 | 182.084–217.636 / 75.065–97.830 | 5.619 → 5.391 | 5620 → 5718 |
| [D1 → D2 same source](d1-retry.json) | 86.463 → 82.272 | 75.739–99.715 / 75.340–108.761 | 6.351 → 2.757 | 5724 → 5682 |

The clean first comparison retains a substantial advantage over the original
CLI (53.0% less median time), **not** a D2-only speedup. The same-source
comparison's 4.85% lower median overlaps strongly with D1, and the noisy first
block moved the other way. Neither a repeatable D2 speedup nor a large
reduction in per-process peak RSS follows from these timings.

### Retained RSS after a long NDJSON record

`cli-recovery-linux-x64.json` is a separate live-pipe probe of the same Release
binary. Five runs per shape; send a warm-up record, a short or 4 MiB record, then
two different short sentinels. Verify every exact CSV row before reading current
`/proc/PID/smaps_rollup` with the child's stdin still open. This is current
resident memory, not peak RSS. In the selected and ignored long-record cases,
the medians were 5,696 KiB just after the long record and 1,664 KiB after the second
small record; short-only stayed at 1,400 KiB. This does not replace the separately
reported selected/ignored peak results.

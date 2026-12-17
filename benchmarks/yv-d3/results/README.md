# Local x86-64 Linux search receipts

CLI and std sources at 3517be51560ff703636ce2e0334ba976b6c9c28a,
compiler SHA-256 5eecc48a485d911196b72b3ca3b7afe3db05773caf3540bc565f36b35ba1c336
(the same binary as the integrated fixed point). The 37,216-byte Release
executable in both measurements and the capped check has SHA-256
0e5126806e07172a16c6f7259c2820bb056377015832ef0fa639af9c46e33074.
See [commands and methodology](../README.md). The independent frozen
manifest c7a0ec46f46e3652582a96844eca52fb5d096807de7e12fab81a0d2afcf0fd75
was committed before testing and never changed.

## Correctness and bounded shutdown

[Debug](check-debug.json) 113/113, [Release](check.json) 117/117, and
[generated-C ASan + UBSan](check-sanitized.json) 113/113 passed. The same
verifier ran without --limited on Debug and sanitizer builds. The latter
ran in a local network-disabled Linux container with libasan present,
ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 and UBSAN_OPTIONS=halt_on_error=1.
The host alone lacked libasan.so.8, so the earlier host-only sanitizer
attempt could not start the program. No sanitizer runs were timed.

All 113 comparisons include exact exit codes and stderr, plus the captured
stdout length and SHA-256 (for sink failures, the observed prefix only).
The four extra Release checks exercised both shapes at jobs 1 and 4 within
24 MiB of address space and 32 descriptors. No timeout or output mismatch
occurred in the working configurations. These bounds apply to this corpus,
not arbitrary directory depth, line lengths, or thread counts.

## Same-binary wall time and peak RSS

AMD EPYC, CPUs 0..3 available, warm cache. Each block includes six alternating
pairs per shape after two warm-up pairs. All 64 executions, including warmups,
agreed with the frozen stdout and stderr and exited 0. No overlapping build was
observed. Both complete blocks are retained: [first](paired.json),
[one full retry](paired-retry.json). No sample was discarded.

| Block | Shape | Jobs | Wall median [min, max] ms | MAD ms | Peak KiB median [min, max] |
| --- | --- | ---: | ---: | ---: | ---: |
| First | Single 32 MiB | 1 | 67.416 [45.635, 74.779] | 7.067 | 1534 [1504, 1600] |
| First | Single 32 MiB | 4 | 87.351 [63.247, 107.834] | 14.372 | 1806 [1648, 1844] |
| First | 4096 × 8 KiB | 1 | 122.301 [100.947, 139.891] | 9.116 | 1572 [1508, 1664] |
| First | 4096 × 8 KiB | 4 | 132.541 [115.601, 137.660] | 5.002 | 1878 [1856, 1916] |
| Retry | Single 32 MiB | 1 | 53.529 [46.619, 70.814] | 5.201 | 1530 [1504, 1632] |
| Retry | Single 32 MiB | 4 | 100.829 [57.445, 129.849] | 12.078 | 1840 [1768, 1856] |
| Retry | 4096 × 8 KiB | 1 | 98.083 [93.623, 101.452] | 3.205 | 1560 [1512, 1568] |
| Retry | 4096 × 8 KiB | 4 | 105.600 [97.720, 144.815] | 7.608 | 1834 [1728, 1872] |

The single-file measurements exceeded the D1 dispersion guard in both
blocks, with 0.514 estimated other busy cores in one retry sample. They are
descriptive only. File-level workers cannot split a single file.

For the 4096-file tree both blocks passed the noise guard. Four jobs took
8.4% and 7.7% longer by median than direct serial scanning, with overlapping
ranges. The four-job arm was slower in 9/12 pairs; its median summed CPU
time was 246.20 vs 119.72 ms and 229.55 vs 95.88 ms. This workload shows no
speedup. Keep the serial default. Batching small results or reducing per-file
setup merits profiling; the data do not isolate a specific cause.

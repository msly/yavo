# A4: two independent applications using the same cursor

`order_check.yv` and `rle.yv` are separate entry points under
[examples/adjacent](../../../examples/adjacent). Both use the same ordinary
`adjacent.yv` module. This is an experimental library candidate, not a new
compiler builtin or a released standard module.

For input `2 2 5 5 5 1 9`, the order checker stops advancing at pair 5 and exits
1; the encoder processes six pairs, checks EOF, and prints four runs. Both
validate the entire integer input before traversing it. They are not streaming
stdin readers. The iterator and the two traversal functions report `no_alloc`;
input preparation still allocates.

The [gate](check.py) builds both actual tools and their isolated index-based
controls in Debug and Release; checks ten valid and five invalid/end-to-end
cases, verifies exact output and first-invalid behavior, and traces early stop.
On Linux it also runs GCC ASan/UBSan on the generated C. The
[independent oracle](oracle.py) cross-checks both tools on 169 deterministic
valid inputs and five malformed cases in each build mode.

```sh
python3 -B experiments/abstractions-2026-12-14/a4/check.py /path/to/yavo --sanitize-cc gcc
python3 -B experiments/abstractions-2026-12-14/a4/oracle.py /path/to/yavo
python3 -B experiments/abstractions-2026-12-14/a4/measure_linux.py /path/to/yavo
```

## Measured on one Linux x86-64 host

Each variant has four runs per tool, in ABBA/BAAB order. Each project starts
with empty project caches and the same restored, prewarmed Zig runtime.
Yavo build caching is disabled. The runtime input is 500,000 repeated integers.
RSS is Linux `wait4` peak accounting for the waited child, not the sum of
simultaneous resident memory for the process tree. Build and run observations
are separated. Times are descriptive, not a statistically established speed
difference. No compiler binary or distribution package is changed.

| Tool | First build median, index → shared | Build peak RSS median | Run peak RSS median | Stripped bytes |
| --- | --- | --- | --- | --- |
| order_check | 369.55 → 376.30 ms | 82,990 → 83,100 KiB | 14,282 → 14,350 KiB | 15,136 → 15,280 |
| rle | 388.15 → 398.55 ms | 83,574 → 83,662 KiB | 14,308 → 14,298 KiB | 15,440 → 15,472 |

[Raw measurements, compiler and source hashes](linux-first-build.json).
The comparison validates practical reuse, not a speedup.

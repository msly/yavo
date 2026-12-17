# YV-D24: strict millisecond RFC 3339 subset

Use the new `std/rfc3339` module. The existing `std/time` and its
`splitUnixMillis` contract are unchanged. No OS clock, time zone database,
C calendar call, or floating-point conversion is involved.

```yavo
use std/rfc3339

fn main() {
    let t = rfc3339.parseUnixMillis("1970-01-01T00:59:59.999+01:00") catch _ { return }
    let text = rfc3339.formatUtc(t) catch _ { return }
    println(t)     // -1
    println(text)  // 1969-12-31T23:59:59.999Z
}
```

The parser accepts exactly
`YYYY-MM-DDTHH:MM:SS[.f|.ff|.fff](Z|+HH:MM|-HH:MM)`, ASCII digits,
uppercase `T` and `Z`, Gregorian local years 0001 through 9999. UTC after
offset application must also lie in 0001–9999. Offsets allow hours 00–23
and minutes 00–59. One or two fraction digits pad right to milliseconds;
more than three are rejected, even if their excess digits are zero.
No silent clipping, rounding, leap seconds, 24:00, local time without
offset, or `-00:00` (unknown local offset). `+00:00` is accepted. No time
zone names, DST inference or locale dates. These are intentionally
tighter application rules than the full [RFC 3339 §4.3 and §5.6–5.7](https://www.rfc-editor.org/rfc/rfc3339.html).
The UTC formatter always emits 24 bytes ending in `.mmmZ`.
The format/parse interval is -62135596800000 through 253402300799999
Unix milliseconds, inclusive. Negative times use the existing
`splitUnixMillis` floor semantics.

`TimestampError` contains a `code` and zero-based input byte `offset`.
Syntax points to the first bad byte (end of input for required bytes
missing); invalid date/time/offset positions point to the offending digits.
Extra precision reports the fourth digit. A conversion beyond the UTC
year range reports the offset marker; a formatting range failure has no
source text and uses offset zero.

## Offline qualification

Use local locked Zig 0.17.1, the standard local `YAVO_HOME` layout, and
private mapped scratch with growth reserved **above** 3 GB / 150,000
inodes. Point `TMPDIR` and both Zig caches there. Build from the committed
seed once; this is targeted qualification, not Full.

```sh
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$SCRATCH/seed"
YAVO="$SCRATCH/seed/yavo"
(cd examples/normalize-timestamps/native-tests && "$YAVO" test --json)
"$YAVO" build examples/normalize-timestamps/main.yv --release -o "$SCRATCH/normalize"
python3 -B examples/normalize-timestamps/check.py "$SCRATCH/normalize"
```

The independent mature-library oracle runs on the local machine only.
Python is test-only and does not enter the library or CLI.

```sh
P=experiments/yv-d24-time/verify
"$YAVO" build "$P/probe.yv" --release -o "$SCRATCH/probe"
python3 -B "$P/differential.py" "$SCRATCH/probe"
timeout 70 python3 -B experiments/yv-d24-time/scale.py "$SCRATCH/normalize" --scratch "$SCRATCH"
```

To repeat the Linux ASan/UBSan oracle without a second selfhost build,
`emit-c` the same probe and use
`cc -std=c17 -O1 -g -fno-strict-aliasing -DYV_ALLOC_CHECK -fno-pie -no-pie -fsanitize=address,undefined -fno-omit-frame-pointer -I compiler/runtime "$PROBE_C" -pthread -lm -o "$PROBE_SAN"`.
Set `ASAN_OPTIONS=detect_leaks=0:halt_on_error=1`, `UBSAN_OPTIONS=halt_on_error=1`
and `YAVO_ALLOC_CHECK=1`, and run the oracle against that executable.
This is not LeakSanitizer qualification. The Linux scale smoke places
the production reader below a 16 MiB address-space limit and checks
all 200,000 output records via expected byte count and streaming hash.

# YV-D2: what is left after the longest record?

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

This isolates **one change** to D1's reusable stdin line reader, not the new
converter and not the performance of the integrated D2 compiler. The D1
application, truth, fixture generator, public API, seed and historical results
are unchanged. The old D1 capacity policy described in its experiment is
historical; D2's policy is below.

## Diagnosis and scope

The [original comparison](../../benchmarks/yv-d1/results/README.md) measured
5,610 → 5,732 KiB of child peak RSS (+122 KiB) using a tile stream ending with
one 4 MiB outlier and an unterminated short line. Replaying those **same
executables** on the same frozen regular file gave 5,612 [5,592–5,708] →
5,670 [5,652–5,756] KiB (+58 KiB). Ranges overlap. The old reader's owned
line is dropped after each row; D1 resets only the String length. Both must
still materialize the long record. In a separate paused-pipe test all three
arms had median 4,392 KiB of anonymous residency just before the long row's
delimiter. Nonanonymous RSS varied across launches (e.g. 1,280–1,364 KiB
for the old reader). The historical meter did not split memory by mapping.
These observations do **not** establish that the entire 122 KiB difference
was caused by retained storage, or that growth was proportional to file size.

What was reproducible: after a huge row, D1 kept the touched pages and its
high-water capacity for **all** later short rows. At 4 MiB + 17 payload bytes
the runtime allocated 8 MiB capacity, not 8 MiB resident. D2 keeps capacity
up to 2 MiB as before. Above that, EOF or a read error drops the allocation.
After two consecutive small rows (each at most 1/16 of capacity) it tries to
shrink to the next power of two covering twice the larger of the last two
lengths, with a 64 KiB floor. This hysteresis preserves reuse on alternating
long/short rows. Repeated outliers separated by two or more small rows may
regrow storage; no promise of fewer allocations for such a stream. A failed
shrink preserves the valid row, and the allocator need not immediately
return pages to the OS. There is no new hard input limit or global state.

## Measurements

[Raw samples](linux-x64.json), Linux x64, same host and locked Zig 0.17.1.
All arms passed D1's frozen 19 checks. File runs use the D1 low-RSS
supervisor, CPU 3, two warmup orders then six forward/reverse rounds per
size. Each output, stderr and status was checked; no concurrent build
detected or measured background load above 0.5 cores. Time medians and
ranges are descriptive only: D1's frozen-file elapsed MAD exceeded 10%.
No speedup claimed. Peak columns are child wait4 ru_maxrss in KiB, not live
memory after the final record.

| Input bytes / profile | D1 peak median [range] | D2 trim peak median [range] | D1 → trim time ms, median [range] |
| --- | ---: | ---: | --- |
| 665,600 short | 1,502 [1,488–1,528] | 1,560 [1,508–1,608] | 2.30 [2.02–2.89] → 2.59 [1.86–2.95] |
| 21,299,200 short | 1,526 [1,476–1,592] | 1,504 [1,480–1,508] | 44.71 [35.12–49.30] → 37.91 [35.99–41.90] |
| 85,196,800 short | 1,506 [1,500–1,596] | 1,512 [1,508–1,584] | 142.02 [137.58–162.75] → 148.84 [134.17–162.72] |
| 46,792,759 frozen | 5,670 [5,652–5,756] | 5,666 [5,664–5,692] | 87.31 [70.21–101.46] → 81.25 [71.45–96.06] |
| 38,076,440 including 16 MiB outlier | 17,998 [17,968–18,036] | 17,990 [17,964–18,044] | 51.41 [46.53–61.53] → 54.62 [48.42–65.11] |

Separate six-round live test: the same executables on a pipe drained to a
blocking stdin read at each checkpoint. Read Linux `smaps_rollup` at that
instant, not the historical maximum. After the outlier and **4,098** short
rows, the same values were already seen after the **second** short row:

| Outlier payload | Old / D1 / trim anonymous KiB, median | D1 → trim resident KiB, median [range] |
| --- | --- | --- |
| 4 MiB + 17 | 292 / 4,392 / 360 | 5,668 [5,656–5,692] → 1,650 [1,632–1,660] |
| 16 MiB + 17 | 292 / 16,680 / 358 | 18,026 [17,944–18,056] → 1,642 [1,628–1,712] |

This is a reduction in **retained live memory**; the initial peak still
scales with the longest row, not merely the scanner's 64 KiB input chunk.

## Replay

Linux, Python 3.11+, readable /proc child wchan and smaps_rollup, GCC and
locked Zig. Set `PAIR` to the unmodified D1 before/after directory from
[run.py prepare](../../benchmarks/yv-d1/README.md); use the compiler at
985e28dc for before and d4180c7c for after. Set `D1_YAVO` and `ZIG` to
absolute paths. Use the integrated D2 checkout as the working directory.
This extracts only the changed reader from its header, not other D2 runtime
edits. Baseline recompilation must match the actual D1 Release executable
byte for byte.

```sh
set -eu
mkdir -p build
D=$(mktemp -d "$PWD/build/rss.XXXXXXXX")
cp "$PAIR/after/main.yv" "$D/main.yv"
(cd "$D" && "$D1_YAVO" emit-c main.yv -o main.c)
cp "${D1_RUNTIME_HEADER:?set the original D1 runtime header, not supplied by this snapshot}" "$D/yavo_rt.h"
cc_release() {
  "$ZIG" cc -std=c17 -fno-strict-aliasing -O2 -s -I"$D" "$D/main.c" -o "$1"
}
cc_release "$D/base"
cmp "$PAIR/after/log-stats" "$D/base"
python3 -B - "$D/yavo_rt.h" <<'PY'
from pathlib import Path
import sys
dst = Path(sys.argv[1])
src = Path('compiler/runtime/yavo_rt.h').read_text()
base = dst.read_text()
end = '/* A NUL-terminated copy of a path'
start = '/* Keep the normal growth/reuse path'
a = base.index('/* `io.readLineInto')
b = src.index(start)
dst.write_text(base[:a] + src[b:src.index(end, b)] + base[base.index(end, a):])
PY
cc_release "$D/trim"
python3 -B experiments/yv-d2-rss/measure.py "$PAIR" "$D/trim" "$D/result.json"
for t in experiments/yv-d2-rss/trim.c experiments/yv-d1/io/runtime_probe.c; do
  gcc -std=c17 -DYV_ALLOC_CHECK -Icompiler/runtime -pthread -O1 -g \
    -fno-omit-frame-pointer -fno-pie -no-pie -fsanitize=address,undefined \
    -fno-sanitize-recover=all "$t" -lm -o "$D/probe"
  ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 "$D/probe"
done
```

Both sanitizer probes passed locally. The new probe observed zero resize
calls after the first allocation series across five alternating long/short
pairs, 8,388,608 → 65,536 B on a successful shrink after an injected failed
attempt, correct 1/16 boundary behavior and zero live blocks on oversized
invalid UTF-8 and EOF. The unchanged D1 probe still passed CRLF, UTF-8,
EAGAIN, mixed reads, 100,000 → 1 growth calls and 132,255 find/split checks.

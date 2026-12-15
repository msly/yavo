# time01: split Unix epoch milliseconds

`use std/time` makes a single ordinary Yavo function available:

```text
splitUnixMillis(timestampMs: int) -> (int, int)
```

The input is a signed count of milliseconds since the Unix epoch. The first
result is whole epoch seconds rounded toward negative infinity. The second
result is the remaining milliseconds in the current second, always from
0 through 999, including before the epoch. All signed 64-bit inputs are
accepted. For example, a timestamp one millisecond before the epoch belongs
to second -1 with 999 milliseconds elapsed in that second.

| Input (milliseconds) | Result (seconds, milliseconds) |
| --- | --- |
| `0` | `(0, 0)` |
| `1501` | `(1, 501)` |
| `-1` | `(-1, 999)` |
| `-1000` | `(-1, 0)` |
| `-1001` | `(-2, 999)` |
| `-9223372036854775808` | `(-9223372036854776, 192)` |
| `9223372036854775807` | `(9223372036854775, 807)` |

```yv
use std/time

fn main() {
    let parts = time.splitUnixMillis(-1)
    println("${parts.0}|${parts.1}")
}
```

Output: `-1|999`. Text and fractional floating-point inputs are compile
errors, not implicit timestamp parses or truncations.

This operation is pure arithmetic and does not allocate on the heap. It does not
read a clock, sleep, format a calendar date, or apply time zones. The
mathematical identity `seconds * 1000 + remainder == timestampMs` holds
using sufficiently wide arithmetic; do not blindly reconstruct it in
`int`, where the intermediate product can overflow near the minimum.

## Reproduce

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/time01/check.py build/seed/yavo
# Linux: also run GCC ASan/UBSan on the generated C.
python3 -B experiments/abstractions-2026-12-14/time01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`. The experimental workflow
also retains the prior std gates, migration CLI, fixed point and frozen
regression checks.

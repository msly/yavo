# fmt01: canonical signed hexadecimal

`use std/fmt` makes a single ordinary Yavo function available:

```text
hex(value: int) -> String
```

It returns an owned string using lower-case ASCII digits, with no `0x`
prefix or leading zero padding. Zero is `"0"`. A negative value has a single
leading minus sign and the hexadecimal magnitude, not the two's-complement
bit pattern. Every signed 64-bit integer is accepted, including the minimum
negative value. The result owns its storage and is not a borrowed view.
This does not change interpolation, introduce a format language, add parsing
or switch locale.

| Argument (decimal) | Result |
| --- | --- |
| `0` | `"0"` |
| `15` | `"f"` |
| `16` | `"10"` |
| `-255` | `"-ff"` |
| `9223372036854775807` | `"7fffffffffffffff"` |
| `-9223372036854775808` | `"-8000000000000000"` |

```yv
use std/fmt

fn main() {
    let value = fmt.hex(-255)
    println(value)
}
```

Output: `-ff`. `fmt.hex("ff")` and `fmt.hex(1.5)` are compile errors,
not implicit parses or conversions. Use the existing interpolation API for
decimal output; add a prefix explicitly if an external protocol requires it.

## Reproduce

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/fmt01/check.py build/seed/yavo
# Linux: also run GCC ASan/UBSan on the generated C.
python3 -B experiments/abstractions-2026-12-14/fmt01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`. The experimental workflow
retains the other std modules, migration CLI, fixed point, and frozen source
and backend checks. The uppercase alphabet, byte padding, format templates,
clock access and locale features are outside this experiment.

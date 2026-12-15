# convert01: parse signed hexadecimal integers

`use std/convert` exposes one ordinary Yavo function:

```text
parseHex(text: str) -> ?int
```

The **entire** input must match `-?[0-9A-Fa-f]+` and represent a signed
64-bit integer. A leading minus is a sign, not a two's-complement bit
pattern. Leading zeroes are allowed; `"-0"` returns `some(0)`. There is no
implicit trimming, radix prefix, plus sign, digit separator or Unicode
digit conversion. Malformed or out-of-range input returns `none`, without
truncation or panic. For example, `""`, `"-"`, `"0xFF"`, `"f "`,
`"8000000000000000"` and `"-8000000000000001"` all fail.

```yv
use std/{convert, fmt}

fn main() {
    let value = convert.parseHex("-0fF") ?? return
    println(value)
    println(fmt.hex(value))
}
```

Output: `-255`, then `-ff`. Every `int`, including `-9223372036854775808`,
round-trips through `fmt.hex` and `convert.parseHex`. The parser needs no
heap allocation and returns a value independent of the original text.
It accumulates a nonpositive value and checks each multiply and subtraction
before performing it. The existing decimal `str.parseInt()` is unchanged.

The gate checks against Python's arbitrary-precision integer conversion
after strict lexical validation. It also checks nine compile-time errors
(including passing an integer, using a moved owner and assigning directly
to nonoptional `int`), import repair, namespace isolation, allocation
analysis, and an independent round trip through `fmt.hex` for every success.

```sh
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/convert01/check.py build/seed/yavo
# Linux: also compile and execute generated C with both sanitizers.
python3 -B experiments/abstractions-2026-12-14/convert01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`.

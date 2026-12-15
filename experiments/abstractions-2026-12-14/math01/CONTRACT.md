# math01: greatest common divisor of nonnegative integers

`use std/math` adds a single ordinary Yavo function:

```text
gcd(a: int, b: int) -> ?int
```

For nonnegative inputs it returns their greatest common divisor using
Euclid's remainder algorithm. `gcd(0, 0)` is `some(0)` by convention;
`gcd(a, 0)` is `some(a)`. It accepts the entire nonnegative range of
`int`, with no multiplication, negation or heap allocation. If either
argument is negative, it returns `none`, even if the other is zero.
It does not silently take absolute values or convert floats.

```yv
use std/math

fn main() {
    let divisor = math.gcd(48, 18) ?? return
    println(divisor)
}
```

Output: `6`. Positive controls include `math.gcd(0, 0)` returning `some(0)`
and the largest signed `int` paired with zero. `math.gcd(-1, 12)` returns
`none`. Passing a string or floating-point value is a compile error.
Existing floating-point functions and constants from `std/math` still work.

```sh
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/math01/check.py build/seed/yavo
# Linux, also check instrumented generated C:
python3 -B experiments/abstractions-2026-12-14/math01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`.

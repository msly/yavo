# random01: deterministic integer state step

`use std/random` adds one ordinary Yavo function:

```text
next(state: int) -> ?int
```

For a state from 1 through 2147483646 inclusive, the result is
`some((state * 48271) % 2147483647)`. Use the returned value as the next
state. Invalid input, including zero, negatives and 2147483647 or larger,
returns `none` before multiplying. The largest possible product fits
in a signed 64-bit integer. This function allocates no heap memory, has
no global state and does not read the clock or the operating system.

A seed of 1 starts the reproducible sequence 48271, 182605794, 1291394886.
The sequence is predictable. Use this for fixtures and repeatable
simulations, not secrets, tokens, security, or cryptography. No distribution
or bounded-range sampling API is introduced here.

```yv
use std/random

fn main() {
    let first = random.next(1) ?? return
    let second = random.next(first) ?? return
    println("${first}|${second}")
}
```

Output: `48271|182605794`. `random.next(0)` and `random.next(-1)` produce
`none`. A string or floating-point argument is a compile error.

```sh
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/random01/check.py build/seed/yavo
# Linux, also check instrumented generated C:
python3 -B experiments/abstractions-2026-12-14/random01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`.

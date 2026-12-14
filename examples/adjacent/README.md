# A3: iterating without collecting the results

This is a library experiment, not a new language protocol. The same explicit
`loop` / `?? return` pattern works for text, windows and owned rows. There is no
new compiler hook, `for` rule or trait.

From the repository root, with a matching Yavo compiler and Zig available:

```sh
yavo check examples/adjacent/main.yv --json
yavo run examples/adjacent/main.yv --release
```

Expected output:

```text
match=9 consumed=2
resume=9,99 consumed=3
rows=2,5;9 remaining=1
```

## A successful step is the unit of consumption

| Source | One step | Where does the result live? |
| --- | --- | --- |
| [Text](../lazy-lines/cursor.yv) | `cursor.next(text, &pos)` advances to the next line boundary. | A view of the external text, not the cursor. |
| [Adjacent windows](adjacent.yv) | `adjacent.next(items, &pos)` returns two integers and increments the starting index by one. | A read-only `?[]int of items`. Windows overlap. |
| [Stack of rows](rows.yv) | `rows.next(&pending)` removes the last row via `pop()`. | An owned `?Vec[int]`. A present but empty row is distinct from EOF. |

For the window API, import `adjacent`, create one `var pos = Cursor{}` and
pass the same unchanged input throughout the traversal. The offset counts
successful **windows**, not elements, bytes or loads. With `[2, 5, 9, 99]`,
the first two windows are `[2, 5]` and `[5, 9]`; stopping there leaves
`[9, 99]` for the next call. For a fixed input of length N there are
`max(N - 1, 0)` windows. Empty or singleton input, an invalid offset and
repeated EOF return `none` without advancing.

The caller can retain two windows while advancing because they borrow the
input, not the cursor. Moving or modifying the owner while either view remains
live is rejected, including through a slice alias. An item truly borrowed from
the cursor (`of buf` in the test fixture) instead prevents another exclusive
advance until its last use. Owned rows can outlive later pops. No rule was
relaxed to fit these examples.

## Reproduce the checks

```sh
python3 experiments/abstractions-2026-12-14/a3/check.py /path/to/yavo
YAVO=/path/to/yavo python3 examples/lazy-lines/test.py
# Linux + GCC: also test emitted C and count wrapped allocation calls.
python3 experiments/abstractions-2026-12-14/a3/check.py /path/to/yavo --sanitize-cc gcc
```

The [gate](../../experiments/abstractions-2026-12-14/a3/check.py) stages the
actual modules, checks two programs in Debug and Release, and verifies six
negative cases by diagnostic code and source line. Static allocation analysis
must report `no_alloc` without unknown effects for `firstAtLeast`,
`adjacent.next` and `rows.next`, but `may_alloc` for the demo's `main`.

On Linux the gate also runs both generated programs under ASan/UBSan. A
separate GCC linker probe counts calls to malloc/calloc/realloc in the emitted
traversal code on **prebuilt** inputs. A million-element input stops at offset
2, resumes at 3 and reaches EOF at 999,999. The probe checks pointer identity
for the borrowed window and transferred row, requires zero wrapped calls in the
measured paths, and verifies that actual vector construction trips the counter.
The probe is test instrumentation, not part of the application.

The input already exists in memory. This avoids building an intermediate
vector of windows; it does not make input acquisition streaming or free. The
[text example](../lazy-lines/README.md) likewise still uses `io.readAll()`.
Neither test measures peak memory, throughput or compiler performance.

## A4: two stdin tools sharing the window module

Build them independently from the repository root. The commands below use
POSIX shell notation.

```sh
yavo build examples/adjacent/order_check.yv --release -o order-check
yavo build examples/adjacent/rle.yv --release -o rle

printf '2 2 5 5 5 1 9\n' | ./order-check  # stderr: pair 5: 5 > 1 (exit 1)
printf '2 2 5 5 5 1 9\n' | ./rle
```

`rle` prints a value and the length of each consecutive run, not a histogram:

```text
2 2
5 3
1 1
9 1
```

- [order-check](order_check.yv) accepts equal neighbors. On nondecreasing
  input, including zero or one value, it prints `ok` and exits 0. Otherwise
  it reports the first descending pair on stderr, exits 1 and prints nothing
  on stdout. Pair 1 compares fields 1 and 2.
- [rle](rle.yv) writes each completed run immediately and flushes the last
  run at EOF. Empty input prints nothing; a single value has count 1.
- Both use [numbers.read](numbers.yv). Input is UTF-8 with ASCII whitespace
  separating decimal signed 64-bit integers. A leading `+` or `-` and
  leading zeros are allowed. The first malformed or out-of-range field
  reports e.g. `invalid integer at field 3` (one-based, exit 2). A read
  failure or invalid UTF-8 reports `could not read UTF-8 input` (exit 3).
  Input errors go to stderr, with no partial stdout.

Validation happens **before** traversal. Even `5 1 bad` exits 2, not 1.
`io.readAll()`, `fields()` and the input integer vector can all allocate.
Early stopping refers to asking for adjacent windows, not reading fewer
bytes. Neither tool collects windows or output runs into another vector.

```sh
python3 experiments/abstractions-2026-12-14/a4/check.py /path/to/yavo
# Also check the generated C on Linux:
python3 experiments/abstractions-2026-12-14/a4/check.py /path/to/yavo --sanitize-cc gcc
```

The [CLI gate](../../experiments/abstractions-2026-12-14/a4/check.py)
checks exit codes and both output streams in Debug and Release. It stages
the [explicit-index controls](../../experiments/abstractions-2026-12-14/a4/explicit/)
beside the same input module. These controls are fixtures only. A separate
copy traces each call to the real `adjacent.next`: the sample above needs
five calls for order checking and seven for RLE (six windows and EOF).
Neither tool asks for a window on malformed input. Static effects must be
`no_alloc` for `checkOrder`, `encode` and `adjacent.next`, and `may_alloc` for
`numbers.read` and `execute`. This is not a claim about allocator calls in
the runtime or OS, or a measurement of total process memory.

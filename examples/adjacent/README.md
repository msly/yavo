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

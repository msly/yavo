# Borrowed text iteration (YV-D1)

These are ordinary functions in the embedded Yavo standard library, not a
new loop protocol. Use one `std/iter` cursor per traversal and keep passing
the same input and separator. The text must already be in memory: this
API does not turn `readAll` into streaming file I/O.

```yv
use std/{iter, strings}

fn main() {
    let log = "WARN first line\r\nINFO last line"
    var rows = Cursor{}
    while true {
        let row = strings.nextLine(log, &rows) ?? break
        var fields = Cursor{}
        let level = strings.nextSplit(row, " ", &fields) ?? break
        if fields.offset > 0 && fields.offset < row.len() {
            let message = row[fields.offset..row.len()]
            println("${level}: ${message}")
        }
    }
}
```

- `strings.nextLine(text: str, pos: inout Cursor) -> ?str of text`
  matches `text.lines()`: LF separates lines, a CR immediately before LF
  is stripped, a bare CR survives. Empty input has zero lines, and a final
  newline does not start another. At EOF the offset equals the byte length.
- `strings.nextSplit(text: str, sep: str, pos: inout Cursor) -> ?str of text`
  matches `text.split(sep)`: literal, non-overlapping matches, empty pieces
  retained. Empty separator gives one piece (the whole input). After a
  match the offset is the first byte after the separator. Offset equal to
  length still has one empty piece pending; -1 means no pieces remain.
- Each call returns one borrowed view, not an owned string. `some("")` is
  distinct from `none`. Results borrow only the source, so two views can
  coexist even after the cursor advances. Never mutate the source while
  a result is live. Repeated EOF, out-of-bounds and mid-UTF-8 offsets return
  `none` without changing the cursor. Cursor values cannot detect a caller
  switching input or separator: start a new cursor for every traversal.
- No result vector is built. A call scans only to its next match, or to
  the end. Extra storage is constant. Search time depends on delimiter
  length; there is no claim of linear worst-case matching for arbitrary
  multi-byte patterns.

## Checks

Use a compiler rebuilt from the updated embedded sources, **not** the
unmodified 0.6.0 snapshot. The optional baseline is used only for an eager
client that predates these APIs.

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B experiments/yv-d1/iter/check.py build/seed/yavo
# Linux: add a baseline compiler, generated-C sanitizers and a separate
# test-only count of direct allocation requests.
python3 -B experiments/yv-d1/iter/check.py build/seed/yavo --baseline /path/to/base/yavo --sanitize-cc gcc
python3 -B experiments/abstractions-2026-12-14/strings01/check.py build/seed/yavo --sanitize-cc gcc
```

The probe compares every yielded view to the old eager APIs **and** compares
framed bytes to an independent oracle. Inputs include 1,048,577 bytes on one
line, 32,769 rows with no final LF, empty and repeated separators, CRLF,
embedded NUL, multibyte UTF-8, and all length 0–3 combinations of `a`, CR,
LF and `雪`. The six rejects pin borrowing violations. Both new functions
must report `no_alloc` without unknown effects.

`cost.yv` measures only the traversal choice on a common in-memory input.
Both paths read the same 32,769 rows and sum the byte lengths of their
first fields; the frozen expected result is 147460. The Linux test links
the same generated C once with GNU ld wrappers around malloc, calloc and
realloc (including buffer growth). It alternates modes for five pairs,
requiring at least a 30% reduction in requests. This includes common input
and argument setup but not libc-internal calls. It is **not** a count of
live bytes, an end-to-end speed measurement, or a streaming log benchmark.
No wrapper is used in production.

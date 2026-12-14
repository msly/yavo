# Lazy lines at user level (experiment)

Print the first N lines containing a literal substring. The two paths use the
same input and output. Only the way they split the text changes. This example
is not a standard-library API, a new `for` protocol or a streaming file reader.

From the repository root, with the native compiler and pinned Zig installed:

```sh
yavo build examples/lazy-lines/main.yv --release -o lazy-lines
printf 'ERROR\r\nERROR\r\nb\n' | ./lazy-lines lazy 1 ERROR
printf 'ERROR\r\nERROR\r\nb\n' | ./lazy-lines eager 1 ERROR
```

Both print `ERROR` and a newline to stdout. Stderr reports the exclusive byte
offset consumed by **line splitting** and the size of the input:

```text
split_bytes=7 input_bytes=16
split_bytes=16 input_bytes=16
```

* `lazy` passes the same text and a mutable byte offset to
  [cursor.next](cursor.yv). Each result is a borrowed `?str of text`.
  A successful call advances past the next LF (or to EOF); `none` means EOF.
  Only a CR immediately before LF is stripped. Empty lines are preserved,
  a trailing LF adds no extra line, and a final lone CR is data. Delimiters
  are ASCII, so these offsets fall on UTF-8 character boundaries. Never reuse
  the offset with different text. Views borrow the input, not the cursor.
* `eager` uses the existing `text.lines()`. Its byte count is inferred from
  its contract and [current implementation](../../compiler/runtime/yavo_rt.h)
  (`yv_str_lines`), which splits the entire input into a `Vec[str]` before
  the first loop iteration. Both paths skip splitting when N is zero.
* The substring is case-sensitive; the empty substring matches every line.
  Bad arguments exit 2, and unreadable or invalid UTF-8 input exits 3.

## What this proves

Both modes still use `io.readAll()` and validate **all** input, even after a
would-be match. Both therefore retain the input string. The cursor needs
constant extra state instead of an additional vector of views. Its offset
is not the number of CPU loads, substring comparisons or bytes read from stdin.

Run the independent expectations and the compiler's allocation analysis:

```sh
YAVO_ALLOC_CHECK=1 python3 examples/lazy-lines/test.py
yavo allocations lazy --file examples/lazy-lines/main.yv --json
yavo allocations eager --file examples/lazy-lines/main.yv --json
```

Set `YAVO` to the compiler path if it is not on PATH. The test includes a
million-line input: ten `ERROR\n` lines then 999,990 `.\n` lines. Both modes
print the same ten matches. The cursor stops splitting at byte 60, versus
2,000,040 for eager splitting. With the Linux x64 compiler at `80d0163`,
the reported effects are `no_alloc` for `lazy`, `may_alloc` for `eager` and
`may_alloc` for `execute`. These are static per-function effects; the optional
checked build detects leaked heap blocks, not total allocations. No wall-time
speedup or peak-memory measurement is implied.

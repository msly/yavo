# Native streaming CSV tests

Run these four ordinary programs with the integrated Yavo compiler and its
configured Zig toolchain. Use an **absolute** path for `YAVO`; the reader
test opens the checked-in UTF-8 file `records.csv` in its working directory.
Copy it too if running outside this checkout. No test writes an input file.

```sh
cd examples/csv-to-ndjson/native-tests
"$YAVO" test
"$YAVO" test --json
"$YAVO" test -- errors_test.yv
```

Discovery should report four passes in filename order. The last command
runs only the negative assertions; they must yield a **passing** test, not
a compiler failure or an unexpected panic.

- `chunks_test.yv`: every split of a 30-byte stream, including between
  doubled quotes and within CRLF terminators and quoted CRLFs. Verify raw
  row/field byte positions, old writer output, no phantom row at EOF, and
  the difference between a blank row and a single empty field.
- `errors_test.yv`: quoted and unquoted errors, UTF-8 byte offsets, raw
  record-size boundaries, the 65,536-field boundary and error precedence.
- `reader_test.yv`: public file reader, borrowed row observations, Unicode,
  doubled quotes, last row without a terminator, repeated EOF, and terminal
  error behavior. The example uses an exact 12-byte header budget.

- `header_test.yv`: opt-in validation after a complete record, physical byte
  offsets, Unicode and CR/LF distinctions, first error precedence, malformed
  metadata, read-only behavior, and ordinary CSV remaining header-agnostic.

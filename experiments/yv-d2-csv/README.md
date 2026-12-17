# YV-D2: write CSV records incrementally

The existing `examples/csv-check` application is a reader, not an encoder.
Its frozen parser is reused unmodified for inverse checks. The new Yavo
writer accepts the same comma and doubled-quote convention without enforcing
the validator's application-specific restrictions on table structure or text.

```yv
use std/{csv, io}

fn export(cells: Vec[String]) -> () ! io.Error {
    return csv.writeRow(cells)
}
```

- `csv.encodeRow(cells: Vec[String]) -> String` borrows cells and returns
  one owned UTF-8 record, including its LF terminator. Quote fields containing
  comma, double quote, CR or LF and double each internal quote. No trimming,
  type conversion, formula protection, control-byte filtering or newline
  normalization. Zero cells yield a bare LF; one empty cell yields `""` and LF.
  Multiple empty cells are separated by commas.
- `csv.writeRow(cells: Vec[String]) -> () ! io.Error` encodes one row and uses
  checked `io.writeAll` on stdout. The transient buffer is proportional to the
  encoded row, not the stream. Neither an implicit header nor a complete table
  is retained. A write failure may leave a partial row; do not retry blindly.

## Verify

From the repository root with the integrated compiler and pinned Zig:

```sh
python3 experiments/yv-d2-csv/check.py /path/to/yavo
# Linux, also check generated C and instrumented error paths:
python3 experiments/yv-d2-csv/check.py /path/to/yavo --sanitize-cc gcc
```

The checker compares 1,128 records byte for byte with Python's `csv.writer`
and round-trips 1,113 compatible records through the Yavo CSV parser.
It includes a 2 MiB field, adjacent quotes, UTF-8, CRLF, bare CR and NUL.
The test transport uses JSON strings so delimiters and line breaks stay
unambiguous. Five compile-time rejections check the API, including ignored
errors. Linux tests ENOSPC via /dev/full; POSIX tests EPIPE using a closed
pipe. Both expect a handled failure, not a panic or successful exit.

For bootstrap only, `--local-module` copies `std/csv.yv` unchanged alongside
the probe and uses a local import. This still requires checked `io.writeAll`.

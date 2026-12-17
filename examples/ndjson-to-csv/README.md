# ndjson-to-csv

Convert UTF-8 logs, one top-level JSON object per physical line, to CSV on
stdout. Requires the YV-D9 compiler (`json.selectObjectInto`, `csv.appendField` and checked
`io.writeAll`), not the 0.6.0-rc.2 package. The program itself is one Yavo
file; Python is only used by the test driver.

```sh
yavo build examples/ndjson-to-csv/main.yv --release -o ndjson-to-csv
./ndjson-to-csv --fields time,level,msg - < service.ndjson > service.csv
printf '%s\n' '{"id":1,"msg":"ready, go"}' 'not json' '{"id":2}' |
  ./ndjson-to-csv --skip-invalid --fields id,msg -
```

The pipe example writes `skipped=1` on stderr and this CSV on stdout:

```csv
id,msg
1,"ready, go"
2,
```

## Contract

```text
usage: ndjson-to-csv [--skip-invalid] --fields NAME[,NAME...] -
```

* Use this argument order. The required `-` means stdin; the shell opens any
  redirected files. Each name is literal, case-sensitive and nonempty.
  Commas delimit names; no trimming, comma escaping, path or expression syntax.
  Duplicate requests repeat a column. The first row is always the selected
  header, including for empty input.
* LF or CRLF ends a record. The last record needs no terminator. Blank lines,
  BOMs preceding a record, non-objects, malformed members (even unselected
  ones), trailing data and nesting past 64 containers are invalid. The root
  object counts as one container.
* Match decoded top-level keys; the last occurrence wins. Missing keys and
  empty strings both produce an empty cell. JSON strings are decoded, including
  surrogate pairs. Other values retain the exact JSON token: `null` is the
  four letters `null`, numbers retain their spelling, and arrays/objects retain
  internal spacing. No type annotations are added.
* CSV rows end in LF. Fields with comma, double quote, CR or LF are quoted;
  quotes inside are doubled. A single empty field is written as `""`.
  Embedded newlines are data inside quoted cells. No formula escaping is done;
  import untrusted logs as **text** rather than evaluating spreadsheet formulas.

## Errors and streaming

* **0**: success. With `--skip-invalid`, invalid records are omitted. On
  successful EOF, stderr reports `skipped=N` only if N is nonzero.
  `--help` alone prints usage on stdout. There is no `-h` alias.
* **1**: `error: read` (including invalid UTF-8) or `error: write` on stderr.
  Neither error is skippable. A failed write of the help text, CSV header
  or data row has the same status and diagnostic. Shell redirection failures
  before launch are outside this program.
* **2**: usage on stderr before any input is read or CSV is emitted.
* **3**: default mode stops at the first invalid record. Stderr reports
  `error: line L byte B` with one-based physical line and zero-based UTF-8
  byte offset in that line (excluding its terminator).

The header and each completed record are written immediately, without waiting
for EOF. Data errors leave earlier output intact, not a partial malformed row.
An output device failure can leave an incomplete write. If partial files are
unacceptable, redirect to a fresh temporary path and rename only on success.
Do not redirect over the input file.

`io.readLineInto` reuses one owned line. `json.selectObjectInto` validates the
whole object and reuses a vector of field offsets. `csv.appendField` copies
borrowed slices directly into one output row; only escaped string values need
a temporary decoded string. One checked `io.writeAll` sends the completed row.
Space depends on the largest line, the selected output row (including
repeated fields), and the field list, not the number of records. This is
not a hard line-size or memory limit.

## Test the executable

```sh
yavo check examples/ndjson-to-csv/main.yv
yavo build examples/ndjson-to-csv/main.yv -o ndjson-debug
python3 -B examples/ndjson-to-csv/check.py ./ndjson-debug
python3 -B examples/ndjson-to-csv/check.py ./ndjson-to-csv

# Linux, from a matching checkout with GCC and ASan/UBSan:
yavo emit-c examples/ndjson-to-csv/main.yv -o ndjson.c
gcc -std=c17 -O1 -g -fno-omit-frame-pointer -fno-pie -no-pie \
  -fsanitize=address,undefined -DYV_ALLOC_CHECK -Icompiler/runtime ndjson.c -o ndjson-san
YAVO_ALLOC_CHECK=1 ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  python3 -B examples/ndjson-to-csv/check.py ./ndjson-san
```

The suite compares exact stdout, stderr and status, including a 2 MiB selected
value and 100,000 records. POSIX checks also require output before input EOF
and controlled broken-pipe failures on the header and on a later data row.
Linux additionally exercises directory reads and writes to `/dev/full`
for both the header and the help text.

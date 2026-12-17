# csv-to-ndjson

Read UTF-8 CSV from a regular file or stdin and write one compact JSON object per data record to
stdout. Keys follow header order. **All values are strings**, including empty
cells, numbers, `null` and leading zeros. Requires a compiler embedding
`csv.open`, `csv.next`, `csv.validateHeader` and `json.appendString`; there is no external converter.

```sh
yavo check examples/csv-to-ndjson/main.yv
yavo build examples/csv-to-ndjson/main.yv --release -o csv-to-ndjson
./csv-to-ndjson --max-record-bytes 2097152 -- events.csv > events.ndjson
```

## Input and limits

```text
usage: csv-to-ndjson [--max-record-bytes N] [--] FILE
```

* Supply one regular file. Use `--` before a name starting with a dash;
  a bare `-` reads stdin. The escaped `-- -` reads a file named `-`.
  A named input is opened once and closed at EOF, on error or on return.
  A final symbolic link and a non-regular named input are rejected. Renaming
  the path does not redirect the reader, but the contents are not a snapshot
  if another writer modifies the already-open file.
* The first record must have at least one field. Header names must be
  nonempty and distinct after decoding, with no trimming, case folding or
  normalization. Every later record must have exactly that many fields.
  A header alone is valid and produces no output.
* A comma separates fields. Double a quote inside a quoted field. Only a
  delimiter, record terminator or EOF may follow its closing quote. LF or
  CRLF ends a record, including across reads. The last terminator is optional.
  Quoted CR, LF and CRLF are retained verbatim. A bare blank line has zero
  fields; `""` has one empty field. Empty fields beside commas are retained.
* The file must be valid UTF-8 without a leading BOM. A U+FEFF inside a
  quoted first name is data, not an initial file BOM. The JSON encoder
  escapes quotes, backslashes and control characters (including NUL).
* The header and each data record separately allow **1 MiB** by default.
  Override once with decimal ASCII digits in 1..16777216 (16 MiB). Count raw
  bytes including commas, quotes and embedded newlines, but not the outer
  LF or CRLF. Exceeding this limit fails instead of truncating. A separate
  65,536-field cap bounds metadata even for rows of only commas.

## Failures and memory

* **0**: success, including standalone `-h` or `--help` (usage on stdout).
* **1**: `error: read byte B` at the attempted refill offset or
  `error: write` on stdout failure, including writing help.
* **2**: usage on stderr for bad arguments, before reading the file.
* **3**: `error: byte B CODE` on stderr. Offsets are zero-based bytes in
  the original file, not characters or physical line numbers.

| CODE | B |
| --- | --- |
| `missing-header`, `bom` | 0 (empty input or first blank record; initial BOM) |
| `empty-header`, `duplicate-header` | Raw start of offending field, including its opening quote |
| `width` | First extra field, or end of a short record before LF/CRLF |
| `utf8` | Start of the invalid UTF-8 sequence |
| `quote`, `after-quote`, `bare-cr` | Stray quote, unexpected byte after closing quote, or lone unquoted CR |
| `unclosed-quote` | EOF (file size in bytes) |
| `record-too-large`, `too-many-fields` | First excess byte, or comma introducing field 65,537 |

`csv.next(&reader)` yields one logical record at a time from chunks of up
to 64 KiB. The CLI calls `csv.validateHeader(&reader.parser)` once, caches encoded keys and
appends values directly to the output buffer. It flushes complete rows with
`io.writeAll` at 64 KiB, EOF or an input error. In stdin mode it also flushes
before blocking for another chunk, so a writer pause does not withhold
already-complete rows. Buffered text is bounded by
64 KiB plus one encoded row. This is not an RSS cap: keys and values can
expand up to sixfold when escaped, plus punctuation and allocation overhead.
Working space depends on header and record sizes, not file length.

On malformed input or read failure the CLI flushes all prior valid rows,
never a partial bad row. If that flush fails, the write error takes precedence.
The device may have accepted only a prefix. For all-or-nothing results,
redirect to a fresh temporary file and rename only after success. Never
redirect over the input file.

## Round trips

Build the reverse converter from this same checkout. Use a scratch directory
for the example files.

```sh
yavo build examples/ndjson-to-csv/main.yv --release -o ndjson-to-csv

# CSV -> NDJSON -> CSV: quoted comma and embedded newline.
printf 'id,msg\n7,"a,b"\n8,"line 1\nline 2"\n' > a.csv
cat a.csv | ./csv-to-ndjson - | ./ndjson-to-csv --fields id,msg - > a.out.csv
cmp a.csv a.out.csv

# NDJSON -> CSV -> NDJSON: preserved leading zeros, quotes, empty and UTF-8.
printf '%s\n' '{"id":"007","msg":"say \"hi\""}' '{"id":"","msg":"中文"}' > b.ndjson
./ndjson-to-csv --fields id,msg - < b.ndjson | ./csv-to-ndjson - > b.out.ndjson
cmp b.ndjson b.out.ndjson

# Independent executable tests; Python is only the test driver.
python3 -B examples/csv-to-ndjson/check.py ./csv-to-ndjson ./ndjson-to-csv
```

These examples use canonical representations. In general CSV quoting and
outer terminators are normalized, and JSON spelling can change. The reverse
converter selects comma-separated names in the specified order: do not use
names containing commas, duplicate names, missing keys or non-string values
for a lossless round trip. Missing and empty both become an empty cell;
non-string tokens return as strings. Import untrusted CSV as text, not
spreadsheet formulas.

The reverse writer also does not force quotes solely for U+FEFF. If the
first header starts with that character, quote that field explicitly before
feeding the file to this reader; a raw leading U+FEFF is rejected as a BOM.

## Reuse without this CLI

See [bounded input streams](../../docs/input-stream.md) for the underlying input API.

`use std/csv`. `csv.open(path, limit)` creates a lazy file reader, and
`csv.stdin(limit)` borrows stdin. `csv.nextBuffered(&reader)` reads only
buffered input: false does not imply EOF. Use `csv.close(&reader)` for
explicit early close; Drop handles ordinary scope exits. Closing a reader
never closes the process stdin descriptor. Do not interleave readers on
stdin: a CSV reader may have staged input it has not yet yielded.
`csv.next(&reader)` returns `bool ! CsvError` (one row, repeatable EOF, or a
terminal error). After a true result, inspect `reader.parser.fields`,
`starts`, `start` and `end` before the next call. The last two are the raw
half-open record range with the outer terminator removed. Copy any cells
that must outlive the current record.

To supply UTF-8 chunks from another bounded source, create
`CsvParser{limit: maxBytes}` and use
`csv.feed(&parser, chunk, &pos)`. Continue in the same chunk at the returned
`pos` after each row. Advance to the next chunk on false; pass only valid
UTF-8 chunks. At actual EOF call `csv.finish(&parser)` to yield any final
unterminated-by-newline record. Do not call `finish` on a read error. The
parser alone treats U+FEFF as ordinary data; only the file adapter enforces
the leading-BOM policy.

`csv.validateHeader(&reader.parser)` is opt-in. Call it immediately after a
successful true record result from `next`, `nextBuffered`, `feed` or `finish`,
before reading another record or editing parser fields. It returns
`CsvError` for blank records, empty or duplicate decoded names, or invalid
record state. The validator does not read input, change the parser or keep
its temporary name set. A false result from the record reader still belongs
to the caller (this CLI reports `missing-header` for an initial false).

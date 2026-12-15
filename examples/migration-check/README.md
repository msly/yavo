# migration-check: check a migration manifest before deployment

A read-only example for the experimental compiler with `std/iter` and
`std/collections`. It validates the declared sequence and prints the first
migration above an applied-version watermark. It never connects to a database,
executes SQL, opens the named migrations, or edits the manifest.

```sh
yavo build examples/migration-check/main.yv --release -o migration-check
printf '001\tcreate users\n003\tadd email index\n009\tarchive\n' > migrations.tsv
./migration-check migrations.tsv 1
# migrations=3 next=3
./migration-check migrations.tsv 9
# migrations=3 next=none
```

The first argument is a file path, not stdin. Each UTF-8 line contains a
positive ID, one tab and a name. Use LF or CRLF; the last line may omit its
terminator. Names must not be empty or ASCII spaces alone, and may not contain
ASCII control bytes or DEL. No header, blank rows, comments or initial BOM.
The empty file is valid. IDs and the watermark use ASCII decimal digits
without a sign, up to 9223372036854775807. Leading zeroes are allowed; ID
equality is numeric. Use watermark 0 for no applied migrations. Gaps are OK;
the supplied watermark need not appear in the manifest.

Exit codes and error order:

* **0**: valid, one line on stdout. `next=none` means that nothing exceeds
  the watermark; this does not verify the history of an actual database.
* **2**: bad arguments (checked before opening the file), size above 1 MiB,
  or malformed row. Row numbers are one-based.
* **3**: read failure or invalid UTF-8 within the size limit (zero-based byte
  offset). UTF-8 validation precedes row parsing.
* **1**: valid rows but a decreasing pair, or an adjacent duplicate. The
  first decrease takes precedence, even if a duplicate appeared earlier.

Only errors go to stderr. `iter.nextAdjacent` checks nondecreasing order;
only then is `collections.firstAdjacentDuplicate` sufficient to find a
repeated ID. `iter.firstWhere` captures the read-only watermark. All three
operate on the same ID buffer.

## Bounded input

`fs.readTextLimited(args[1], 1048576)` accepts exactly 1 MiB at EOF. The first
extra byte returns `.TooLarge`: the CLI prints `manifest exceeds 1048576 bytes`
to stderr and exits 2 without parsing or printing a partial result. The limit
counts bytes, not characters. It takes precedence over invalid UTF-8, even if
the invalid byte occurs at the start of an oversized file.

The limit bounds input, not total process memory: `lines()` creates line views
and the CLI stores numeric IDs. This is not a constant-space streaming parser.

## Repeatable gate

```sh
python3 -B examples/migration-check/check.py /path/to/yavo
# Linux only: also compile the emitted C under GCC ASan/UBSan.
python3 -B examples/migration-check/check.py /path/to/yavo --sanitize-cc gcc
```

The gate builds Debug and Release and checks 43 cases per executable, including
an absent file, a non-ASCII path containing spaces, numeric overflow, malformed
suffixes after earlier order errors, multibyte characters at the 1 MiB limit,
size versus UTF-8 error precedence, and valid and truncated UTF-8 crossing a
64 KiB boundary. It checks exact exit status, stdout, stderr and unchanged
input bytes. On Windows only, stdout/stderr CRLFs are normalized to LF for
comparison.

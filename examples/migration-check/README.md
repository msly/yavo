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
* **3**: read failure or invalid UTF-8 (zero-based byte offset). The entire
  file is read and decoded before the size and grammar checks.
* **1**: valid rows but a decreasing pair, or an adjacent duplicate. The
  first decrease takes precedence, even if a duplicate appeared earlier.

Only errors go to stderr. `iter.nextAdjacent` checks nondecreasing order;
only then is `collections.firstAdjacentDuplicate` sufficient to find a
repeated ID. `iter.firstWhere` captures the read-only watermark. All three
operate on the same ID buffer.

## I/O limit exposed by this example

`fs.readText` allocates the whole file **before** the 1 MiB guard. The guard
limits subsequent parsing, not memory usage during input. `lines()` also
creates a vector of line views, and this example stores numeric IDs. Use
small, trusted manifests. The next useful filesystem operation would be a
bounded read that stops at the first excess byte and reports a distinct size
error, without silently truncating the input. Its contract would need to cover
short reads, split UTF-8 sequences, EOF and error precedence. This example
does not provide that API or claim constant-space streaming.

## Repeatable gate

```sh
python3 -B examples/migration-check/check.py /path/to/yavo
# Linux only: also compile the emitted C under GCC ASan/UBSan.
python3 -B examples/migration-check/check.py /path/to/yavo --sanitize-cc gcc
```

The gate builds Debug and Release and checks 38 cases per executable, including
an absent file, a non-ASCII path containing spaces, numeric overflow, malformed
suffixes after earlier order errors, both sides of the size limit, and valid
and truncated UTF-8 crossing a 64 KiB boundary. It checks exact exit status,
stdout, stderr and unchanged input bytes. On Windows only, stdout/stderr CRLFs
are normalized to LF for comparison.

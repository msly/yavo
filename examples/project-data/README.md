# Streaming CSV project

Two applications share the same ordinary user library, `lib/table.yv`. It loads
`lib/internal/shape.yv` transitively, relative to the entry directory rather
than to its own directory. The library streams one CSV record at a time via
`std/csv`, with a 1 MiB byte limit per record, and checks the header and row width.
It handles UTF-8, quoted fields and CRLF through the standard library.

Run from this directory (use `.exe` for the two output names on Windows):

```sh
yavo check count.yv
yavo check contains.yv
yavo fmt --check count.yv contains.yv table_test.yv lib/table.yv lib/internal/shape.yv
yavo build count.yv -o project-count
yavo build contains.yv -o project-contains
./project-count fixtures/valid.csv
./project-contains fixtures/valid.csv name 'oak, red'
yavo test
yavo test --json -- table_test.yv
```

The programs print `2` and `found`, respectively. `project-contains` can
return as soon as it finds a match; it does **not** validate later records.
A missing match prints `not found`. Usage errors exit 2; file and data errors
exit 3 with a zero-based byte position where available.

The native test repeats full consumption, early return and error return within
one process. To check descriptor release without relying on process exit,
on a POSIX host build the test normally and run its binary under a small
descriptor limit:

```sh
yavo build table_test.yv -o project-table-test
(ulimit -n 32; ./project-table-test)
```

The adjacent compile-failure fixture is not a `*_test.yv` program.
`yavo check reject_live_row.yv` must fail with E0102: the next read would
invalidate the live field view.

The lookup uses an owning String row through a borrowed, fallible generic
window and returns without copying it. [Composition regressions](composition/README.md)
compare inline `try`, a temporary and explicit type arguments using that same
user library, and check loan and error diagnostics.

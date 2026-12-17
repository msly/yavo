# yv-search

Search a UTF-8 file or a directory tree for a literal substring. Requires the
matching compiler and standard library with `std/args` and `std/input`.
The application is written in Yavo; Python only drives black-box tests of
the executable.

```sh
yavo build examples/yv-search/main.yv --release -o yv-search
./yv-search 'error:' examples/yv-search/main.yv
./yv-search -j 4 -c 'use std/' examples/yv-search
./yv-search -- '--jobs' examples/yv-search
```

## Contract

```text
usage: yv-search [--count] [--jobs N] [--] PATTERN PATH
```

* Options come before the two nonempty operands. Use `--` before a pattern
  starting with `-`. Each option is allowed once. `--jobs` (`-j`) takes an
  unsigned decimal integer from 1 to 16; the default, 1, scans serially.
  `--help` or `-h` alone prints usage on stdout.
* A match writes `path:line:content` and LF. Line numbers start at 1. Matching
  is case-sensitive and literal, without regex syntax, Unicode normalization
  or cross-line matches. Multiple occurrences on one line produce one record.
  `--count` (`-c`) writes `path:matching-lines` and LF once per successfully
  scanned file, including zero. No combined total.
* Siblings are ordered by UTF-8 bytes and visited depth first, even with
  multiple workers. Symlinks (including a symlink root) and special files are
  skipped. Paths retain the supplied root. CR/LF in a file name is an error,
  not an extra output record. Colons and terminal control characters are not
  escaped; this is display output, not a machine-safe interchange format.
* A line ends at LF or CRLF; the final line need not end in LF. A bare CR
  remains data. The limit is 8 MiB per line in bytes excluding its terminator.
  Invalid UTF-8, NUL bytes (binary input) and oversized lines are errors;
  no replacement text or truncated lines are emitted.

Exit **0** means at least one hit (or help), **1** means no hits, and **2**
means an error, even when other files had hits. Bad arguments print usage on
stderr. File diagnostics take the form `error: kind: path`, where `kind` is
`walk`, `read`, `utf8`, `binary`, or `line-too-long`. Paths with line breaks
give `error: path contains newline`. Processing continues with later files.
Matches already streamed from a failed file remain on stdout, but the file
does not get a count. A failed output write reports `error: write` and stops;
a partial record may have been written. Redirect outside the searched tree
to avoid reading the output back in.

Use a stable input tree. The walker checks for links and the matcher opens
each regular file once, with no final symlink following. A path replacement
does not redirect an already-open scan; in-place edits are not snapshotted,
and this is not a sandbox against changes to ancestor directories. The matcher
uses `input.open` and explicitly closes the stream before the final
unterminated line or count. On early return, Drop closes it instead.
`input.readBlock` combines short reads into the same 64 KiB blocks as
the old positional reader, preserving the order of errors and complete lines.
A directory with an invalid UTF-8 entry name fails traversal at that
directory; its siblings can still be read.

## Memory and ordering

The serial path scans each file directly. In parallel mode the coordinator
keeps a sliding window of at most `N` jobs and drains them in traversal order.
Each job's channel holds one record, so a worker that gets ahead must wait
rather than buffer the rest of its file. Working memory also depends on line size
and the directory entries needed to sort siblings. It is not a hard RSS cap.

## Test the executable

```sh
yavo check examples/yv-search/main.yv
yavo build examples/yv-search/main.yv -o search-debug
python3 -B examples/yv-search/check.py ./search-debug
python3 -B examples/yv-search/check.py ./yv-search

# Linux, matching checkout, GCC with ASan/UBSan:
yavo emit-c examples/yv-search/main.yv -o search.c
gcc -std=c17 -O1 -g -fno-omit-frame-pointer -fno-pie -no-pie \
  -fsanitize=address,undefined -DYV_ALLOC_CHECK -Icompiler/runtime \
  search.c -pthread -lm -o search-san
YAVO_ALLOC_CHECK=1 ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  python3 -B examples/yv-search/check.py ./search-san
```

The suite checks exact status, stdout and stderr, including a 64 KiB UTF-8
split, the 8 MiB limit and a final line without LF. POSIX tests also cover
symlink loops, a FIFO, closed pipes, `/dev/full` when available, and file
and directory permission errors when run as a non-root user. Each process
has a 30-second timeout.

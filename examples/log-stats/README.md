# log-stats: count levels in a stream

Build with a YV-D1 compiler that exposes `io.readLineInto` and
`strings.nextSplit`. These additions are not in the 0.6.0-rc.2 package.
The application itself is a single Yavo file with no private runtime hooks.

```sh
yavo build examples/log-stats/main.yv --release -o log-stats
printf 'INFO request ok\r\nWARN retrying\nnot a log\nINFO done' | ./log-stats -
# DEBUG=0 INFO=2 WARN=1 ERROR=0 malformed=1
./log-stats --strict - < service.log
```

The required `-` means standard input. The shell opens any redirected file.
A record is an uppercase level (`DEBUG`, `INFO`, `WARN`, `ERROR`), a literal
ASCII space, then a nonempty UTF-8 message. No trimming: a second space counts
as message content. A tab instead of the separator, a BOM before the level,
unknown levels and empty records each count as one malformed line.

LF terminates a line; a CR immediately before it is removed. A bare CR is
data. A final unterminated line counts; a final LF adds no record. Empty input
reports five zero counts. No result is printed until EOF.

* **0**: summary on stdout, or a short usage line for `--help`.
* **1**: stdin read failure or invalid UTF-8 anywhere, including after a
  malformed row in strict mode. Stderr: `error: read`. No partial summary.
* **2**: invalid arguments; usage goes to stderr before any read.
* **3**: `--strict -` encountered malformed records. Same complete stdout
  summary as normal mode; not a read error.

The reader reuses one owned string. The counter views only the first field
using a fresh `Cursor` for each line: its offset points after the separator,
or is negative if there was no separator. The level view expires before the
next read. There is no vector of words or retained input history. Memory
scales with the longest line, not the entire stream; this is not a byte cap.
The reader still validates the entire line as UTF-8, including the message.

## Test the real executable

```sh
python3 -B examples/log-stats/check.py /path/to/yavo
# Linux: repeat with generated C under GCC ASan and UBSan.
python3 -B examples/log-stats/check.py /path/to/yavo --sanitize-cc gcc
```

The tests check the exact exit status and both output streams. They cover
pipes, files, mixed LF and CRLF, missing final LF, a 2 MiB message, 200,000
records, UTF-8 crossing a buffer boundary and a Linux directory descriptor
that causes an actual read error. Only Windows output newlines are normalized.

To inspect costs, run `yavo allocations record --file examples/log-stats/main.yv --json`.
The classification is `no_alloc` for the record counter, not for the whole
process: argument handling and growing the reusable line buffer can allocate.

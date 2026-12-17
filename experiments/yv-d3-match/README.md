# YV-D3: bounded text matching

`fs.readTextChunk(path, offset, maxBytes) -> String ! fs.ReadError` reads a
regular file at an absolute byte offset. Require `offset >= 0` and
`maxBytes >= 4` (otherwise `.InvalidLimit`), reject NUL in paths
(`.InvalidPath`) and report native open/read/seek errors as `.Io(code)`.
The returned UTF-8 prefix contains at most min(maxBytes, 65536) bytes.
Advance by its **actual** length and continue until empty (EOF), not merely
until a short chunk. An invalid or incomplete sequence after valid text
ends the prefix. The next call at that sequence returns `.Utf8(offset)`
with the absolute byte position, as does starting on a continuation byte.
NUL in content is valid for this API.

Each call opens and closes independently. The final path component must
not be a symlink (Windows: reparse point). On POSIX, nonblocking open
followed by a regular-file check also rejects a FIFO with no writer.
There is **no snapshot** across calls or protection against a concurrent
replacement of a parent directory. Use a stable input tree.

`examples/yv-search/matcher.yv` uses the existing `strings.nextSplit`
cursor. It borrows complete LF-delimited rows, buffers only fragments,
and transfers formatted matches to the bounded channel (or writes directly
if none). A line counts once for any number of case-sensitive, literal
matches. No Unicode normalization or BOM stripping. The matcher treats
NUL as binary input, rejects invalid UTF-8, and accepts up to 8 MiB
**bytes** per logical row excluding LF or CRLF. A bare final CR is data.
A final LF does not add an empty row. On failure, complete rows already
sent stand; no count is emitted for that file.

From the repository root, using a compiler built at this revision:

```sh
python3 experiments/yv-d3-match/check.py /path/to/yavo --cc gcc
```

Without `--cc gcc`, only native Debug/Release and type rejects run.
`--cc gcc --cc-only` exercises generated C on Linux with the local
runtime header, live-block checks, ASan/UBSan, and D1's linker allocation
counter. The Python oracle is test-only. The probe drains a one-slot
channel concurrently, including a closed-receiver test, and compares
the same input with direct serial output. No timing assertions.

# Bounded file and standard-input reads

This contract is for the experimental compiler branch. Existing unbounded
imports, functions, error types and matching behavior are unchanged.

| Module | Operation | Complete result |
| --- | --- | --- |
| `std/fs` | `readBytesLimited(path: str, maxBytes: int)` | owned `Vec[byte]` or `fs.ReadError` |
| `std/fs` | `readTextLimited(path: str, maxBytes: int)` | owned `String` or `fs.ReadError` |
| `std/io` | `readAllLimited(maxBytes: int)` | owned `String` or `io.ReadError` |

The count is bytes, not Unicode characters. The operations succeed only with
the complete input through EOF. Empty input fits a zero cap; a file or stream
of exactly the cap fits. Once excess input is observed, return `.TooLarge`:
never return a truncated successful prefix. A larger input can be rejected
without waiting for EOF or reading its remainder. Negative caps return
`.InvalidLimit` without opening a file or reading from stdin. Other path
and I/O errors keep the meanings of their unbounded counterparts. For text,
invalid UTF-8 at or below the cap reports its byte offset; if excess has
already been observed, `.TooLarge` wins.

These are blocking, bounded *whole input* operations, not streaming APIs.
A stream that has supplied exactly the cap but remains open can still block
while waiting for EOF or the first excess byte. On stdin an error is not
transactional: the capped prefix is consumed on overflow and the first excess
byte stays buffered. This is a byte boundary; the next text read may start
inside a Unicode character. The cap controls the result buffer, not the
process RSS or the fixed scratch buffer. No new socket or
filesystem write capability is involved.

## Verification gates

Run using the experiment's fixed-point compiler and its locked Zig:

```sh
python3 -B experiments/abstractions-2026-12-14/bounded-read01/check.py /path/to/yavo
python3 -B examples/migration-check/check.py /path/to/yavo
# Linux only: independently compile emitted C with GCC for ASan and UBSan.
python3 -B experiments/abstractions-2026-12-14/bounded-read01/check.py /path/to/yavo --sanitize-cc gcc
python3 -B experiments/abstractions-2026-12-14/bounded-read01/resource_check.py /path/to/yavo
```

Native CI builds the committed seed at its fixed point on each host, preserves
the old public-import gate, runs the migration example and checks the frozen
source and backend cases. It is triggered only on experimental branches.

## Linux preflight

The seed compiler had equal emitted C and equal native binaries at the fixed
point; its own build driver reproduced the same C. Compiler SHA-256:
`1cc4917b337c3998c1fefbe48292c85714304c115b62cddbe798e60f90435308`.
Using this exact compiler, all 62 functional cases passed in each of Debug,
Release and generated-C ASan/UBSan; seven negative compilation checks passed.
The migration CLI passed 43 cases in each of those three configurations.
Frozen checks returned 622/622 original programs, 960/960 positive fixtures
and 2/2 backend groups. The prior std import gate still passed.

The resource gate passed 21 Linux cases: live writers did not need to close
before `.TooLarge`, queued bytes beyond the single excess-byte probe stayed
untouched, and the Release probe rejected a 256 MiB sparse file at a 17-byte
limit while under a 64 MiB address-space ceiling. Tiny input with a 256 MiB
or INT64_MAX cap still succeeded under that same ceiling. This is an
operational bound check, not a benchmark or RSS claim.

For direct C checks of buffer capacity, lookahead and descriptor cleanup,
see the GCC ASan/UBSan command at the top of [runtime_probe.c](runtime_probe.c).

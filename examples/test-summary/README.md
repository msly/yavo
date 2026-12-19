# yavo-test-summary

A four-module Yavo command-line application that recounts archived test logs and
checks their declared summaries. It is the first application in the SH-4 work;
the original development and acceptance records remain below. The complete
input, output and error contract is [SPEC.md](SPEC.md).

## Build and use

Prepare the native compiler and pinned Zig using the repository's
[source build instructions](../../README.md#build-and-use). From the repository root:

```sh
build/seed/yavo build examples/test-summary/main.yv --release -o yavo-test-summary
./yavo-test-summary \
  experiments/coldstart-2026-11-21-r4/evidence/yavo-verification.log \
  experiments/coldstart-2026-11-21-r4/evidence/rust-verification.log
```

An installed matching `yavo` can replace `build/seed/yavo`. On Windows, use the
corresponding `.exe` names. Rust is not required for the current build. The CLI accepts
`[--] LOG...`; use `--` before a filename that begins with `-`. `--help` prints
the usage line. Paths remain in argument order, including repeated paths.

The two archived inputs each report 18 passed tests and 4 passed requirements.
The application emits a TSV header and one row per file, with actual counts and
an `ok`, `failed` or `mismatch` status. Backslash, TAB, LF and CR in paths are
escaped so every row remains one TSV line.

Exit statuses are 0 for valid logs without failures, 1 for a test/requirement
failure or summary mismatch, 2 for usage or malformed logs, and 3 for file-read
or UTF-8 decoding errors. SKIP does not itself cause failure. A hard error in any
file suppresses the whole stdout table. Previously emitted mismatch diagnostics
remain on stderr, followed by the hard-error diagnostic.

## Source structure

| Module | Responsibility |
| --- | --- |
| `main.yv` | Validate arguments, read files, retain successful rows, select exit status |
| `parser.yv` | Validate physical lines, ASCII separators, identifiers, records, counts and duplicates |
| `stats.yv` | Count actual records and compare declared totals |
| `report.yv` | Escape paths, render TSV, and emit stable diagnostic codes |

All work occurs in `execute`, which returns before `main` invokes `os.exit` for
a nonzero result. Parsing and reporting do not terminate the process, so their
owned inputs, containers and error values leave scope on ordinary return paths.
Input is read as a whole UTF-8 file. Its supported format is the archived
verification-log grammar in SPEC.md.

## Development evidence

[evidence/DEVELOPMENT.md](evidence/DEVELOPMENT.md) records the initial authoring
and compile sequence. Each authoring compiler invocation is preserved in
`evidence/compile-attempts/` with the four source snapshots, command, diagnostics,
exit status, elapsed time and source/compiler/runtime/toolchain identities.
Provider token usage and cost were unavailable and remain unknown.

The author's real-input smoke result is `evidence/real-input-smoke.json`.
Independent acceptance passed on Linux x86-64, Windows x86-64 and macOS arm64:
each platform ran 71 applicable scenarios in Debug, Release and an exit-cleanup
helper, for **213 successful executions** (142 normal plus 71 cleanup checks).
Two independent Release builds produced identical C and binaries within each
platform. The cleanup helper checks tracked heap balances; it is not ASan.
See the [local summary](../../compiler/validation/test-summary-2026-11-23.json)
and [native CI index](../../compiler/validation/batch28-native-2026-11-23.json)
for source identities, output checks, reproducibility and archived evidence.

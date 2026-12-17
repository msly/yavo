# D25: one owner for bounded input

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Start from D24 `3f2b579ab32d923cb6f6bd4c5bec0bf065037c6a`. Use
[`std/input`](../../docs/input-stream.md) for both files and stdin.
The owner is still `Input: Drop`; the only representation change in
[`input.yv`](../../std/input.yv) is field visibility. There is no new Box,
forwarder, second destructor or allocation for privacy. Read buffers and
returned strings/vectors can still allocate.

## Migrating local experiments

The [0.6.x stable list](../../docs/v0.6.0-compatibility.md#2-稳定小型-cli-的最小集合)
does not cover these later, unpublished modules or their representation.
D23 protected only callers that opted in. Keeping that design would leave
the same ownership invariant optional. D25 intentionally breaks the
following **source** uses; it does not change the language's default
field visibility or import resolution.

| D24 | D25 |
| --- | --- |
| `use std/ownedinput`, `OwnedInput` | `use std/input`, `Input` (remove a duplicate import) |
| `ownedinput.openOwned`, `ownedinput.stdinOwned` | `input.open`, `input.stdin` |
| `ownedinput.readOwned`, `ownedinput.readBlockOwned`, `ownedinput.readBytesOwned` | `input.read`, `input.readBlock`, `input.readBytes`, respectively |
| `ownedinput.closeOwned` | `input.close` |
| `Input{token: 0}`, reading, mutating or borrowing a field | Use `input.stdin()` for stdin and `input.open(path)` for a file. Move the whole value or pass it by `inout`. There is no raw-token adoption or extraction. |
| Observing `stream.offset` | Count returned bytes if needed. For failures use `InputError.offset`, which may include bytes not returned by a failed block read. |

The two high-level modules become one, two owner types become one,
and 12 public operations become six. `InputError.{code,offset,osCode}`
stays public. All seven owner fields (`token`, `offset`, `mode`, `tail`,
`bad`, `eof`, `failed`) are now private, including those with defaults.
No production caller needed a progress query. Byte limits, EOF, UTF-8
carry, error offsets, borrowed stdin and invalidation **before** close
are unchanged.

* [Search](../../examples/yv-search/matcher.yv) changes three calls,
  keeping the fixed-block policy. [Timestamp normalization](../../examples/normalize-timestamps/main.yv)
  changes four calls, keeping raw short reads. Together: seven renamed
  calls, two imports, one `inout` type. No extra read or close.
* [CSV](../../std/csv.yv) already uses `input.read` and keeps
  `CsvReader.stream: ?Input`. [Base64](../../examples/base64/main.yv)
  already uses `input.readBytes`. No caller rewrite needed for either.
* The [original D23 reproducer](../yv-d23-input/compat/two-imports.yv)
  stays unchanged. Its `OwnedInput` comes from `other`, not the standard
  library. It also reads `r.offset` (line 6, column 41): that read is
  deliberately rejected now. Replacing **only** `r.offset` with `0`
  isolates the name lookup, which must work with both compilers. The
  [earlier prototype's ambiguity](../yv-d23-input/compatibility.md) was
  at column 16, not 41. Historical D23 tests still describe that branch.

## Boundary

[D21 privacy](../yv-d21-fields/README.md) restricts fields, not built-in
functions. [The type checker](../../selfhost/types.yv) and
[code generator](../../selfhost/codegen.yv) expose `fs.openInput`,
`fs.readInput` and `fs.closeInput`. There is no general rule granting
these primitives exclusively to one importer. D25 adds no module-name
exception. [The runtime](../../compiler/runtime/yavo_rt.h) pins live
file slots during reads, invalidates a token before waiting for readers
and rejects stale generations even when an OS descriptor is reused.
It does **not** check who supplies a live integer token. Low-level code
can bypass the stream protocol. This is not process isolation.

## Offline checks (Linux)

Use the repository root with the referenced fixtures and D24 Git objects
present, absolute paths to the D24 compiler (`D24`) and local locked Zig 0.17.1 (`ZIG`),
and the standard local `YAVO_HOME` layout. Use fresh private scratch
(`SCRATCH`) with the expected growth **above** 3 GB and 150,000 free
inodes; point `TMPDIR` and both Zig caches there before running anything.
Python 3.11+, procfs and util-linux are test dependencies only. Build
the D25 seed once, or reuse the compiler and fixed-point receipt from
that exact tree. Do not use a D24 binary to check the new embedded std.

```sh
set -eu
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$SCRATCH/seed"
D25="$SCRATCH/seed/yavo"
P=experiments/yv-d25-input
python3 -B "$P/verify/check.py" "$D24" "$D25" --scratch "$SCRATCH"
(cd "$P/runtime" && "$D25" test --json)
"$D25" build "$P/runtime/input_test.yv" --release -o "$SCRATCH/input"
python3 -B "$P/runtime/observe.py" "$SCRATCH/input"
(cd experiments/yv-d14-stream/native && "$D25" test --json)
```

The differential runs `check --json` only; it never executes forged
owners. The runtime test moves a live owner with a pending UTF-8 byte.
Its companion observer checks descriptors in a **live** child, including
fd 3 reused for a different inode, and pauses a writer between fragments
to distinguish immediate progress from fixed-block reads.

Run the unchanged application oracles against new Release executables:

```sh
for app in yv-search normalize-timestamps base64 csv-to-ndjson ndjson-to-csv; do
    "$D25" build "examples/$app/main.yv" --release -o "$SCRATCH/$app"
done
python3 -B examples/yv-search/check.py "$SCRATCH/yv-search"
python3 -B examples/normalize-timestamps/check.py "$SCRATCH/normalize-timestamps"
python3 -B experiments/yv-d16-base64/verify/check.py "$SCRATCH/base64" "$SCRATCH/base64.json" --limited
s=experiments/yv-d14-stream/verify
"$D25" build "$s/lifetime.yv" --release -o "$SCRATCH/csv-lifetime"
python3 -B "$s/streams.py" "$SCRATCH/csv-to-ndjson" "$SCRATCH/ndjson-to-csv" "$SCRATCH/csv-lifetime"
```

For additional short-read and close-error injection use the two
[D15 lifetime runs](../yv-d15-search/lifetime/README.md) with
`YAVO="$D25"`. These commands are a reproduction recipe, not a claim
that Full or every optional run was performed.

To reproduce the instrumented owner check, emit C for
`runtime/input_test.yv` and compile it with
`cc -std=c17 -O1 -g -fno-strict-aliasing -DYV_ALLOC_CHECK -fno-pie -no-pie -fsanitize=address,undefined -fno-omit-frame-pointer -I compiler/runtime "$INPUT_C" -pthread -lm -o "$INPUT_SAN"`.
Run the same `observe.py` on that binary with
`ASAN_OPTIONS=detect_leaks=0:halt_on_error=1`,
`UBSAN_OPTIONS=halt_on_error=1` and `YAVO_ALLOC_CHECK=1`.
This is not LeakSanitizer qualification. The generated owner probe is
also checked for Box allocation calls. D26 (HTTP ownership) and D27
(import-name semantics) are separate batches, not part of this change.

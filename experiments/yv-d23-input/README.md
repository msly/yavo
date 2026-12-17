# YV-D23: opt-in ownership for file and stdin reads

`std/input` is unchanged. For code that does not need the old public
record, import `std/ownedinput`. This explicit import keeps existing
programs from seeing a new unqualified type name merely because they
already import `std/input`. The new move-only `OwnedInput` stores the
original `Input` **inline** behind one private field; the forwarding layer
does not allocate a Box, copy the read state, or create a second handle.

| Existing `std/input` operation | Opt-in `std/ownedinput` operation |
| --- | --- |
| `open(path)`, `stdin()` | `openOwned(path)`, `stdinOwned()` |
| `readBytes(&source, limit)` | `readBytesOwned(&source, limit)` |
| `read(&source, limit)`, `readBlock(&source, limit)` | `readOwned(&source, limit)`, `readBlockOwned(&source, limit)` |
| `close(&source)` | `closeOwned(&source)` |

The same `InputError` payload, byte offsets, short-read/EOF rules,
UTF-8 carry, and ordinary/text-block distinction apply. The nested
old owner handles Drop. Explicit close invalidates the original state
before closing, so repeated close performs no second native close.
A borrowed stdin is not the descriptor's owner. Closing or dropping a
stdin wrapper leaves fd 0 and its shared cursor available; this API does
not introduce concurrent stdin ownership.

D21's source-level privacy prevents outside construction of the owner,
access to or replacement of its hidden input, and borrowing it out.
This is not a sandbox: the old public `Input` remains usable exactly as
before, and `std/fs` still provides low-level integer input APIs. A
stale token is not a live handle because the runtime verifies its
generation and pins it for operations. That is not a check of which
high-level wrapper an API caller owns. No direct token export or
integer adoption is offered by the new type.

The search matcher opts in internally without changing its CLI or
fixed-width reader behavior. CSV still exposes
`CsvReader.stream: ?Input`; rather than break that public shape, D23
keeps it on the old API and repeats the real streaming regression.

## Offline acceptance

Use local Zig 0.17.1. Put all build and test outputs/caches on a verified
private scratch mount with room above 3 GB and 150,000 free inodes. Set
`YAVO_HOME` for that Zig; bind `TMPDIR`, `ZIG_GLOBAL_CACHE_DIR`, and
`ZIG_LOCAL_CACHE_DIR` to scratch.

```sh
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$SCRATCH/seed"
YAVO="$SCRATCH/seed/yavo"
V=experiments/yv-d23-input/verify
python3 -B "$V/check.py" "$YAVO" --scratch "$SCRATCH"
"$YAVO" build "$V/owned_test.yv" --release -o "$SCRATCH/owned"
python3 -B "$V/observe.py" "$SCRATCH/owned"
"$YAVO" build examples/yv-search/main.yv --release -o "$SCRATCH/search"
python3 -B examples/yv-search/check.py "$SCRATCH/search"
```

For CSV run the unchanged D14 stream verifier with fresh Release
`csv-to-ndjson`, `ndjson-to-csv`, and `experiments/yv-d14-stream/verify/lifetime.yv`
as described in [its README](../yv-d14-stream/verify/README.md).
Full is not repeated here. The regression artifacts also exercise the
D21 privacy probes and D22's targeted comparison matrix with the D23
compiler.

The Linux search comparison keeps the D15 single-open binary as a
baseline. It reuses D15's stable-file, absolute-offset and interrupted
consumer tests, but intentionally skips D3's large file-tree workload.
To reproduce the new side of the paired comparison:

```sh
s=experiments/yv-d15-search/verify
sed -e 's/{fs, input, io, os}/{fs, ownedinput, io, os}/' \
    -e 's/input.open(/ownedinput.openOwned(/g' \
    -e 's/input.readBlock(/ownedinput.readBlockOwned(/g' \
    -e 's/input.close(/ownedinput.closeOwned(/g' "$s/offset.yv" > "$SCRATCH/offset-owned.yv"
"$YAVO" build "$SCRATCH/offset-owned.yv" --release -o "$SCRATCH/offset-owned"
python3 -B experiments/yv-d23-input/search-differential.py \
    "$D15_SINGLE_OPEN_SEARCH" "$SCRATCH/search" "$SCRATCH/offset-owned" "$SCRATCH"
```

The optional Linux GCC ASan/UBSan repeat of the ownership probe uses
`emit-c`, then `cc -std=c17 -O1 -g -fno-strict-aliasing -DYV_ALLOC_CHECK -fno-pie -no-pie -fsanitize=address,undefined -fno-omit-frame-pointer -I compiler/runtime "$OWNED_C" -pthread -lm -o "$OWNED_SAN"`.
Set `ASAN_OPTIONS=detect_leaks=0:halt_on_error=1`,
`UBSAN_OPTIONS=halt_on_error=1` and `YAVO_ALLOC_CHECK=1` before
`python3 -B "$V/observe.py" "$OWNED_SAN"`. The FD observer measures live
processes, not their post-exit FD counts; this is not LeakSanitizer
qualification.

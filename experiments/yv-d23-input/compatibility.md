# D23: why input ownership is opt-in

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

## What D22 callers can rely on

[The stream guide](../../docs/input-stream.md) requires factories and says
not to change internal state. It does **not** forbid observing progress.
At `d2559d0`, `let r = input.stdin()` followed by `println(r.offset)`
checks. The original type also allows field access to its token. Neither
of these facts makes constructing a token by hand supported usage. The
[0.6 compatibility list](../../docs/v0.6.0-compatibility.md) doesn't
promise a stable representation for this later addition.

The full Git tree, not just the sparse checkout, contained 20 direct
imports: 17 D14/D15 fixtures, Base64, the search matcher and CSV. No
external consumer used an `Input` field directly. Apparent accesses
included error offsets, a search cursor and CSV parser state. CSV does,
however, expose `CsvReader.stream: ?Input`; changing that type would
break typed clients. Keep both legacy types and the original functions.

```sh
# Historical query: INPUT_BASE names an independently supplied historical tree.
git grep -lE '^use std.*\binput\b' "$INPUT_BASE" -- '*.yv'
git grep -nE 'Input\{|fs\.(open|read|close)Input\(' "$INPUT_BASE" -- '*.yv' ':!selfhost/std_source.yv'
```

## Why not add a public type to std/input?

The first prototype did that. In [the reproducer](compat/two-imports.yv)
an unrelated module already exports `OwnedInput`. The old code passed
D22 but failed that prototype with **E0010 at 6:16**: two imports now
supply the same unqualified name. Qualifying the old name would work,
but require changing the caller. A separate import keeps old code working.
D22 and the split-module D23 stage 1 produced byte-identical
`check --json` stdout and stderr and identical exit codes for the
20 original files (11 accepted, 9 expected rejections) and seven
compatibility controls. The two non-entry modules were checked through
a minimal importer. These are front-end comparisons, not runtime tests.

To compare the collision fixture, set both compiler variables to
absolute executable paths:

```sh
cd experiments/yv-d23-input/compat
set -eu
before=$("$D22" check two-imports.yv --json)
after=$("$D23" check two-imports.yv --json)
test "$before" = "$after"
```

## Migration and limits

Use `std/ownedinput` instead of `std/input` where a caller can change
the owner type. For example, a search-like consumer still fills a fixed
block before decoding:

```yavo
use std/{input, ownedinput}

fn first(path: str) -> String ! input.InputError {
    var file = try ownedinput.openOwned(path)
    let chunk = try ownedinput.readBlockOwned(&file, 65536)
    try ownedinput.closeOwned(&file)
    return chunk
}

fn main() {}
```

For a paused pipe use `stdinOwned` and `readOwned`, not the block policy.
For raw input use `readBytesOwned`. Read limits, short reads and error
offsets follow the corresponding legacy call. No raw-handle constructor, extractor,
or unchecked adoption of a legacy owner is provided. The private inline
field reuses the original move and Drop path. There is no additional
Box or second close callback; this does **not** mean the reads themselves
are allocation-free. Explicit close invalidates first, even if the OS
reports failure; Drop on normal early return is best effort. The stdin
wrapper owns its read state, not the underlying descriptor.

**This is a source boundary, not a runtime capability system.**
The public `fs.openInput`, `fs.readInput` and `fs.closeInput` primitives
still accept ordinary integer tokens where a handle is needed (see
`selfhost/types.yv` and `selfhost/codegen.yv`). A caller already holding
a valid token can bypass the stream protocol. In
`compiler/runtime/yavo_rt.h`, `yv_input_acquire` checks liveness and
pins the file during a read; `yv_input_close` invalidates before waiting
for outstanding reads. These checks reject stale file tokens, but do
not authenticate the caller or isolate code in the same process. Don't
mix low-level operations with a managed stream.

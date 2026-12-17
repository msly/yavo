# D29: generic borrowed adjacent windows, candidate only

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

D29 starts from `1d83a2a`. The public implementation on
`yv-d29/integration` deliberately stays unchanged. The separate
`yv-d29/next-adjacent-candidate` ref replaces only the window function
signature and refreshes the embedded sources and seed:

```yavo
pub fn nextAdjacent[T](items: []T, pos: inout Cursor) -> ?[]T of items
```

There is one body and no new public API name or compiler special case.
It returns a borrowed slice of the passed input, not the cursor,
advances by one only when a two-element window exists, and leaves the
cursor unchanged for negative starts, EOF or other out-of-range starts.
Tests include a live view while advancing the independent cursor and
E0102 when mutating the source before a subsequent view use. The
real [D18 query-pair fixture](matrix/README.md) contains owned strings,
and named inputs work with inferred and explicit types.

## Why it is not merged

The historical [compatibility guide](../../docs/v0.6.0-compatibility.md)
documents an experimental shipped int API; D29 additionally requires
that old int source continue to work. The native driver verifies both
of these programs actually ran before the change:

```yavo
// ids: Vec[int], with an independently owned Cursor
let _ = iter.nextAdjacent(ids[0..2], &pos)
let _ = iter.nextAdjacent(maker.borrow(ids), &pos)
```

The qualified function returns the view borrowed from `ids`.
The generic candidate rejects both at the call with E0001 before
codegen, and produces no executable; spelling the outer
`iter.nextAdjacent[int]` restores both. Name-binding the returned
slice first also works for the tested cases. Neither is a source-
compatible replacement. An untyped empty literal already failed on
D28 and is not a new regression. More examples and exact spans:
[compat](compat/), [risk](risk/README.md), [matrix](matrix/README.md).

The existing `migration-check` application happens to use a named int
buffer. Its passing regression suite therefore does not cover this
failure. The old and candidate migration C differ globally in generated
symbol order. The two int window bodies are identical modulo symbol
numbering and still call `yv_vec_slice` once.

**Unchanged APIs.** The D28 compiler rejects a callback parameter on
a generic `firstWhere[T: Copy]`; returning an owned match from
`[]String` is not the same as returning `?&String` and cloning would
introduce a cost. Separately, an Eq-constrained duplicate prototype
works for some non-int elements but also breaks a historical direct
int slice call. A tuple can satisfy the Eq bound and still reject the
comparison operator in its body. These are runnable fixtures in
[risk](risk/README.md), not changes to the shipped APIs.

## Reproduce offline

The bundle contains two refs. Fetch it locally into a repo containing
the D28 base. Private archives are not distributed with the public snapshot; the paired experiment is historical only. The current integer API can be tested from the public checkout.
Use the locked Zig and keep at least 3 GB / 150,000 free inodes after
expected growth; put `TMPDIR` and both Zig caches in private scratch.
`D28` and `CANDIDATE` are paths to the two embedded compilers.

```sh
set -eu
# Archival procedure only: in an independently supplied historical candidate tree.
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$OUT/seed"
CANDIDATE="$OUT/seed/yavo"
# In the integration worktree:
p=experiments/yv-d29-iter
python3 -B "$p/compat/check.py" "$D28" "$CANDIDATE" --scratch "$OUT"
python3 -B "$p/offline_gate.py" migration-check "$D28" --sanitize-cc gcc
python3 -B "$p/offline_gate.py" migration-check "$CANDIDATE" --sanitize-cc gcc
python3 -B "$p/offline_gate.py" iter01 "$CANDIDATE" --sanitize-cc gcc
python3 -B "$p/offline_gate.py" collections01 "$CANDIDATE" --sanitize-cc gcc
mkdir -p "$OUT/alloc"
python3 -B "$p/alloc/check.py" "$CANDIDATE" --out "$OUT/alloc"
```

The [matrix](matrix/README.md) intentionally exits 2 to signal the
observed compatibility failures and writes its detailed receipt.
The allocator probe links only the emitted C with counted
`malloc/calloc/realloc` calls in a 128-traversal window after data
construction. It measures **zero** in the borrowed walk; an injected
control allocation is detected. This is not a claim about constructing
inputs or other APIs. Linux ASan/UBSan and the runtime live-allocation
guard were enabled. LeakSanitizer was disabled in copies in memory
because the historical gate's LSan run fails under this sandbox's
ptrace; the historical test sources and oracles are untouched.

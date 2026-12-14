# collections01: first adjacent duplicate, borrowed

This is an experimental project-local module, not the released `std/collections`.
The implementation is ordinary Yavo and composes the existing `iter.nextAdjacent`
and `adjacent.Cursor`. No new cursor, allocation, callback contract, compiler
intrinsic, or file-I/O feature is added.

```yv
use collections
// Module interface:
pub fn firstAdjacentDuplicate(items: []int) -> ?[]int of items
```

The function returns the first equal neighboring pair in encounter order,
stopping on the match. The result has length two and borrows the original
input. Empty input, a singleton, or input with no equal neighbors returns
`none`. Equal values separated by another value do not count.
The function creates a local cursor and does not materialize a collection.

The external consumer covers an input slice with two matching pairs and
checks that the first wins; it also holds two read-only results simultaneously.
It consumes a result through `iter.firstWhere` with a noncapturing predicate.
Two further cursors interleave on different owners and reach EOF independently;
repeat EOF is stable only for unchanged input. Create a new cursor for
a different traversal: the cursor stores a position, not input identity.
Two negative controls expect `E0102` for mutation and move of the original
owner while direct and sub-slice results remain live.

Run from the repository root using the A2-qualified compiler and locked Zig:

```sh
python3 -B experiments/abstractions-2026-12-14/collections01/check.py /path/to/yavo
python3 -B experiments/abstractions-2026-12-14/collections01/check.py /path/to/yavo --sanitize-cc gcc
```

Linux result (2026-12-14 UTC): exact output in Debug and Release and from
GCC 12 ASan/UBSan generated C, 2/2 exact rejection cases, 3/3 `no_alloc`
effects covering collections, iter, and adjacent. The iter01 and A4
exact-output/sanitizer gates were rerun unchanged and passed. The compiler
SHA-256 and cross-platform A2 gate provenance are recorded in [iter01](../iter01).

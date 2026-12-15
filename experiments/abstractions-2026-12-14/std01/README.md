# std01: importing Yavo source modules

This experiment turns the project-local iter01 and collections01 APIs into
standard imports in the experimental compiler. It does not change an existing
release. The user project needs only its own source, not a copy of this tree
or a standard-library environment variable.

Start with [consumer.yv](consumer.yv) for both modules or
[standalone.yv](standalone.yv) for collections with the existing Deque/Heap.
`use std/{iter, collections}` is equivalent to two explicit imports. Names
introduced by an import are file-local: importing collections does not
re-export iter. Do not also import a project module under the same alias.

- `iter.firstWhere(items: []int, predicate: fn(int) -> bool) -> ?int`
  returns the first matching **value**, in order, or `none`. It stops on a
  match. Pass a named function from the calling module, or an inline closure
  with supported read-only captures. The callback is synchronous; storing
  or forwarding it is not supported. Its allocation effect is unknown.
- `iter.nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int of items`:
  start with `var pos = Cursor{}`, then pass `&pos`. Each success advances
  by one and returns a two-element view. At EOF it keeps returning `none`
  without advancing. Use a new cursor when changing input.
- `collections.firstAdjacentDuplicate(items: []int) -> ?[]int of items`
  returns the first **neighboring** equal pair, not a global duplicate.
  Both view operations are `no_alloc` and borrow the input, not the cursor.
  A previous window stays valid across another step; do not mutate the
  backing collection until the last use of its views.

The algorithm sources are [iter.yv](../../../std/iter.yv) and
[collections.yv](../../../std/collections.yv). The seed embeds their source
text so it travels with the compiler binary. The ordinary module loader
parses and checks each reachable module once; there are no new codegen
intrinsics. For old Deque/Heap-only files, importing collections does not
load extra declarations. Project files cannot replace a standard import.
When editing the canonical modules run `python3 -B tools/seed/embed_std.py`
and follow the usual seed update procedure; do not hand edit the mirror.

From the repository root, with the locked Zig installed:

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/std01/check.py build/seed/yavo
# Linux, also run GCC ASan+UBSan and allocation tracking:
python3 -B experiments/abstractions-2026-12-14/std01/check.py build/seed/yavo --sanitize-cc gcc
```

Use `build/seed/yavo.exe` on Windows. The gate checks exact Debug and Release
output for three projects outside the repo with invalid same-name files,
allocation reports, real source manifests, and six diagnostic locations:
alias conflicts in both orders, an unknown function, a predicate mismatch,
an outstanding input borrow, and a missing direct import.

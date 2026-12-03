# collections73 contracts

31 compact entry programs: 12 run, 18 reject, and 1 shared unsupported.
Expected output and first diagnostic codes come from the frozen
`compiler/target/release/yavo`; every run contract also passes with
`YAVO_ALLOC_CHECK=1` and empty runtime stderr.

The run cases cover:

- Deque ring growth/wraparound, both ends, empty pops, generic functions,
  read-only element borrows, independent owned clones, and logical reverse Drop.
- Heap scalar, String, user Drop, borrowed str and dynamic interface elements;
  typed/block callbacks; by-value Copy captures and moved owned captures.
- Saved capture destruction after heap elements, reverse capture order, and
  cleanup when a later tuple component exits through `try`.
- Fields and Box projections, Vec-indexed collections, receiver evaluation once,
  two-phase receiver reads, and direct calls on returned `&inout` receivers.

Rejections pin capture-after-move (E0402), borrowed-owner/capture consumption
(E0401), capture mutation and readonly Deque mutation (E0014), saved captures
containing str/Vec[str]/RefMut (E0307), retained borrowed elements (E0102), storing
borrows through inout collection parameters (E0306), indexed receiver reservation
(E0403), absent collection defaults (E0405), Heap clone (E0001), constructor fields
(E0001), and missing std/collections import (E0010).

The shared-unsupported contract is Deque.reserve: runtime capacity helpers do
not establish a public language method, and stage0 rejects it with U0001.
A direct `transfer(Heap[int].by(...))` is outside stage0's implicit generic
inference; the generic Heap run passes a named value instead. A String stored
as a Deque[str] element uses an explicit slice, matching the sink argument rule.

Private oracle records, source/compiler hashes, manifest fragment and the
candidate comparison script live in `compiler/target/collections73-fixtures/`.
`compare.py <compiler> [stem...]` supports focused rechecks; focused results go
to candidate-focused.json so they do not replace the full candidate report.

Seven original batch48 Heap cases are promoted in place from unsupported to
run under batch collections73: int/String/Copy-tuple elements, Copy capture,
block comparator, user-call comparator and owned capture. Their original IDs,
paths and source bytes remain unchanged. The private candidate manifest includes
these seven alongside the 31 new contracts (38 comparisons total); their oracle
records are preserved separately in promotions-oracle.json.

The temporary-receiver contract also covers String.push and integer-key Map
set/update with literal arguments. A separate E0403 rejection pins a temporary
Vec receiver that still borrows lists while its push argument reads lists.len().

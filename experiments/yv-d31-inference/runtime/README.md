# D31 runtime and ownership probes

Each call is a separate program to avoid first-error masking. Use a locally
built compiler and a private scratch directory with the agreed disk margin:

```sh
python3 -B experiments/yv-d31-inference/runtime/check.py "$YAVO" --scratch "$OUT" > "$OUT/runtime.json"
```

Run from the D31 checkout. This uses the original D30 check / JSON / emit-c
harness, D29 linker wrapper and GCC with YV_ALLOC_CHECK. The import is a local
byte-pinned copy of the int module or the D29 single-signature overlay, not
a change to the embedded stdlib. The explicit control changes **only the
outer** nextAdjacent. The D30 compiler exits 1 at this gate; a candidate must
exit 0. This supplements, not replaces, the frozen D29 and D30 gates.

* int baseline: 6 successful programs, 8 E0102 mutations and 2 E0303 escapes.
* Generic overlay, int and Entry (owned String): only the named buffer and
  its borrow conflict work for both types. The other 10 successes and 18
  intended errors are blocked by E0001. The explicit control recovers all
  12 executable programs and 20 expected errors; it gets no migration credit.
* The 20 executed arms include original, inferred and explicit controls.
  Each has the expected trace and cursor. In particular, the nested call
  advances the shared cursor once, returns a pair to the outer call, never
  runs the fallback and yields no outer pair. The two-parameter producer
  prints receiver, key and body in that order. Both owners remain usable
  after the last borrow. Mutation during use and returning a borrow from an
  undeclared source are separate, compile-only rejects.
* The measured interval excludes setup and later pushes. Every executable
  has zero wrapped malloc/calloc/realloc calls there and one malloc on the
  immediately following injected control. No generated C contains a call
  to yv_string_clone or yv_box_alloc. This does not assert an allocation
  property for any rejected expression or for the whole program.

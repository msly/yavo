# Candidate matrix

Run from the integration checkout, with both compilers built from their
respective refs. Keep the scratch directory private and above the D29
space/inode limits. The supplied compiler paths should be absolute.

```sh
set +e
python3 -B experiments/yv-d29-iter/matrix/check.py "$D28" "$CANDIDATE" --scratch "$OUT" >"$OUT/matrix.json"
rc=$?
set -e
test "$rc" = 2
```

Exit 2 is a **compatibility failure**, not a successful release gate:
the report lists previously valid calls that the generic candidate
rejects. Unexpected probe outcomes fail independently. The suite
checks human-readable and JSON diagnostics, emits C for accepted
programs, compiles with host C and `YV_ALLOC_CHECK`, and validates
exact runtime output. [The query fixture](query.yv) walks real
`std/url` query pairs with owned String fields. [The String fixture](strings.yv)
does the same for a sequence of owned strings. The cursor fixture
covers exhaustion, empty/single input and independent traversal state.
The allocation experiment separately instruments real allocator calls,
and the [native-driver repro](../compat/) verifies exact before/after
behavior with Zig. The old receipts and tests are not replaced.

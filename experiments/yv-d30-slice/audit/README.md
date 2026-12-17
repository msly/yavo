# D30: audit beyond the D29 frozen matrix

Use the D29 integration compiler and the D30 **compiler-only** binary.
This is a separate adversarial set, not more rows to add to the D29 total.
Fixtures use ordinary adjacent modules. The reference is `6b649c0:std/iter.yv`;
the candidate varies only the three type positions of the window signature.
Neither the repository library nor an embedded compiler is rewritten.

```sh
p=experiments/yv-d30-slice/audit
python3 -B "$p/check.py" "$OLD" "$NEW" --scratch "$OUT" > "$OUT/audit-compiler.json"
python3 -B "$p/check.py" "$OLD" "$NEW" --scratch "$OUT" --migration --cc gcc > "$OUT/audit.json"
```

Use an existing private output directory. The first gate requires unchanged
old inference, diagnostics and C for 13 controls and all 35 original-signature
fixtures. It additionally requires 10 successful recoveries and 10 exact
original error recoveries on the generic overlay. The second gate requires all
old successes and first errors, and runs accepted sample C with the runtime
allocation checker. Its **exit 1 is a failed migration**, not a passing test.
The C probe does not replace the native Zig driver or count allocation calls.

D30 recovers 10 of 21 old successes in this adversarial set. The minimal
remaining forms are ordinary inputs, not requests for new APIs:

* `a ?? src` (`a: ?[]int`), `maker.view(seq) ?? src`, or even
  `iter.nextAdjacent(seq, &pos) ?? src` as the next window's input.
* A static method, an import alias matching an imported type, a tuple member
  slice, or a generic owner's instance method.
* An explicit generic with a fixed result, two type arguments or a bound,
  and a nested `[]Vec[T]` producer.

All 21 original and 21 explicit controls run. The explicit arm isolates
inference; adding explicit arguments to existing callers is not a fix.
Of 14 old negatives, 10 regain their original diagnostics; private fields,
a non-exported or missing function, and conflicting inner generic arguments
remain rejected but masked by the outer inference error on the overlay.
Whole JSON is compared for unchanged sources. Comparing different `iter.yv`
sources uses the exact diagnostic object and human text, not manifest hashes.

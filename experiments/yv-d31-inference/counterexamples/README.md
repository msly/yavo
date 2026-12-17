# D31: when the type of a producer depends on the consumer

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

These are **additional counterexamples**, deliberately selected for failure.
Do not add them to the frozen D29 or D30 denominators. Use a private existing
scratch directory with space for one small host executable and generated C.

```sh
p=experiments/yv-d31-inference/counterexamples
python3 -B "$p/probe.py" "$D30" --scratch "$OUT" > "$OUT/baseline.json"
# Exit 1 is a failed migration, not a successful test. Compare the receipt separately.
cmp "$p/observed.json" "$OUT/baseline.json"
python3 -B "$p/probe.py" "$D30" --candidate "$NEW" --scratch "$OUT" > "$OUT/candidate.json"
```

The D30 checker runs `check`, `check --json`, and `emit-c` and builds
successful public, inferred and explicit samples with host GCC and
`YV_ALLOC_CHECK`. This is not a compiler build or an allocation count.
The reference uses embedded `std/iter`. For exact JSON spans use a local
`iter` copy of the same frozen source; `use std/iter` and `[int]` each
shift byte offsets. The overlay must hash to the original D29 candidate.
Explicit type arguments are controls only.

D30 public and explicit: 7/7 outputs and 5/5 first errors agree at the same
line and column. Inferred overlay: 0/7 and 0/5. All 12 report an unbound outer
call. Five separate controls isolate why eager checking is not a safe fix:

* `none ?? seq[0..3]` is valid as the old argument and as an initializer
  with type `[]int`; checking it alone loses the Optional context. The
  side-effect probes print `lhs` once and `rhs` only for absence. The two
  explicit producer arguments also rely on int → ?int and String → str.
* In the static/module name collision, `let a = maker.borrow(seq)` prints
  `static`. But `maker.borrow(seq).len()` fails to infer the unrelated
  module function's second type parameter. In f683cbc, `methodValue`
  tries the declared static method first; `methodResultType` looks at the
  imported module first. `receiverType` is not a neutral call resolver.
* `maybe(seq, missing()) ?? take2[int](seq, true)` must report the unknown
  function on the left. The isolated right-hand side has a real arity
  error; preparing that instance first would mask the earlier error.
  The three mutation controls must still report E0102, not simply reject.

A shared query would need to return the same chosen declaration as the
real checker, represent contextual and unresolved inputs without committing
instances or emitting diagnostics, and leave checking, evaluation and
borrow tracking to the original left-to-right pass.

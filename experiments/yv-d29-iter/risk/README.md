# Why a signature-only change is not source compatible

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Reproduce with the **D28** compiler and a local Git checkout containing
`1d83a2a12a4f4b19b95c9d4fb8e521aafc77cf88`:

```sh
python3 -B experiments/yv-d29-iter/risk/witness.py "$D28_YAVO" "$SCRATCH" > risk.jsonl
```

`$SCRATCH` must be an existing directory. The script reads the frozen Git
objects, including on sparse checkouts, and writes only temporary fixtures.
It tests local copies of the modules so the compiler and inference rules
are held fixed. It changes the import spelling to use the local module,
then changes only the proposed signatures. This is diagnostic evidence,
not a build or execution test of the embedded candidate. Each of the 38
cases checks both `check --json` and `emit-c` (25 accepted, 13 rejected per
command), including the matched rejection text and absence of C on error.

[The RC2 compatibility guide](../../../docs/v0.6.0-compatibility.md), §3.2,
lists all three functions as shipped experimental helpers, not guaranteed
for arbitrary element types. The D29 bar additionally protects previously
working int source, including direct calls with slice expressions.

* **Borrowed windows.** `let ids = [1, 2]` and a cursor work with either
  signature. `iter.nextAdjacent(ids[0..2], &pos)` works on D28 but fails
  E0001 with `nextAdjacent[T]`. The same happens with a qualified function,
  an explicitly or implicitly specialized generic helper, or a method
  returning the view. Naming the slice or explicitly applying **the outer**
  function works, but requires changing existing source. Bare `[]` already
  fails E0001 on D28; it is not evidence of a new regression.
* **Value-returning predicates.** The existing named function and captured
  predicate from `std01/consumer.yv` pass. A callback parameter on a generic
  function is rejected at the declaration (U0001; see the D28 parser).
  Even removing the callback, `for x in xs { return some(x) }` over
  `[]String` produces `?&String`, not `?String`. A Copy bound excludes that
  input; an implicit clone or borrowed result would change the contract.
* **Equality.** A generic `[T: Eq]` duplicate search accepts `str`, owned
  `String`, and a user-defined Eq struct. A plain struct fails its bound.
  More subtly, `(int, int)` passes the bound but the operator inside
  `pair[0] == pair[1]` fails E0501; see the comment above `boundSatisfied`
  in D28 `selfhost/types.yv`. There is also an actual int regression:
  `collections01/duplicates.yv` uses `firstAdjacentDuplicate(owner[4..6])`.
  The historical program, with only its obsolete `use adjacent` removed,
  still passes when only the window helper is generic. Generalizing the
  duplicate helper too breaks this call; `firstAdjacentDuplicate[int]`
  restores it. No historical sources or expected results were changed.

# iter01: small ordinary Yavo library draft

**Status: prepared, not accepted.** Run the gate below only after the Linux,
Windows and macOS A2 Seed and Native Core jobs and all three A1/A2 feature
steps pass. This is a project-local module, not a released `std` import.

## Interface

```yv
pub fn firstWhere(items: []int, predicate: fn(int) -> bool) -> ?int
pub fn nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int of items
```

- `firstWhere` checks the input in encounter order, calls the predicate only
  as needed, and returns the first matching **value** or `none`. It accepts a
  named function, a direct noncapturing closure, or a direct closure with a
  supported read-only capture. A named predicate is an unqualified function
  in the calling module. The callback is synchronous and cannot escape.
- `nextAdjacent` uses the existing `adjacent.Cursor` and delegates to
  `adjacent.next`. Successful calls produce a width-two, stride-one view.
  It advances one position per successful call and does not advance at EOF.
  The returned view borrows `items`, not `pos`; another call can advance
  while an earlier view is live, provided the input owner remains valid.
  Construct a fresh cursor when changing the input. This contract uses the
  existing `of items` borrow rule; it adds no `for` lowering or new value type.

## Expected outcomes

- Named, direct noncapturing and read-only capturing predicates are imported
  consumers of the module. An input where reaching a later item would panic
  proves that the match stops the search. Empty/no-match returns `none`.
- On `[2,5,9,12]`, the three windows are `[2,5]`, `[5,9]` and `[9,12]`.
  Two views may be used together, then the cursor resumes and reaches EOF.
  Empty or single-element input advances zero times.
- Moving or mutating the input owner while a returned view is live is rejected.
  Invalid callback signatures and storing/forwarding a callback are rejected.
  End a view's last use before mutating its owner.
- `nextAdjacent` should report `no_alloc`; `firstWhere` should retain the
  `unknown` effect of calling a user-supplied predicate. That effect does not
  imply allocation in the adapter, nor does a stack-only adapter make every
  predicate allocation-free.

## Run after the A2 gate is green

Use the A2-qualified compiler and its locked Zig toolchain:

```sh
python3 -B experiments/abstractions-2026-12-14/iter01/check.py /path/to/yavo
python3 -B experiments/abstractions-2026-12-14/iter01/check.py /path/to/yavo --sanitize-cc gcc
```

The second command is Linux-only. Check the returned exit status, exact expected
outputs/diagnostics, allocation effects and generated-C sanitizer results. These
are acceptance criteria, not results for this draft. The A4 sources and paired
measurement receipt are unchanged.

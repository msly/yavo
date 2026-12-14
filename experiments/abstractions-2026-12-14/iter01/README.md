# iter01: small ordinary Yavo library draft

**Status: Linux acceptance passed on the A2-qualified compiler.** Run the gate below only after the Linux,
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

## Linux acceptance receipt

A2 prerequisite: [five original legs](https://github.com/msly/yavo/actions/runs/49339395814)
on `b24c088713238332d4d49b32a197676ef8443d1a`, plus [macOS Native rerun](https://github.com/msly/yavo/actions/runs/49369440213)
on its workflow-only child `b82bc7d5460deb411fe919957e38650adcdedf22`.
All three Native jobs passed the A1/A2 callback step. The initial macOS Native
job was cancelled before any step because it received no runner.

On 2026-12-14 UTC, the command with `--sanitize-cc gcc` exited 0 with
`iter01 passed`: two external consumers passed Debug, Release and
generated-C GCC 12 ASan/UBSan, all 12 exact diagnostic cases and all five
effect assertions passed. Compiler SHA-256:
`ef31395f1bcf6773e627cd88e014a0fb6a90be4d08f299dc712ead906bac9bd5`.
The locked Zig is 0.17.1. This receipt covers the module on Linux, not a
macOS/Windows test of the module itself. No compiler or prior A4 file changed.

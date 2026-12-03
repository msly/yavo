# interface72 contracts

29 entry programs: 11 run, 17 reject, and 1 shared unsupported. The two
`iface72_*.yv` files are imports for `run_modules.yv`, not entry programs.
Expectations were obtained from the frozen stage0 compiler at
`compiler/target/release/yavo`; positive programs ran with `YAVO_ALLOC_CHECK=1`.

The run contracts cover struct and enum implementations; readonly, inout, and
sink dynamic receivers; borrowed return lifetimes; concrete Box erasure in
assignments, arguments, returns, fields, Vec, Optional, and Map; container clone
independence; user Drop and sink cleanup; multiple and empty interfaces; forward
declarations; generic function bounds and erasure; qualified public modules;
owned and inout nonreceiver arguments; Result and Box returns; and stable Vec
sorting through dynamic float methods.

The rejection contracts cover declaration and signature validation, nominal
implementation requirements, missing and unknown methods, interface mismatch,
generic bound failure, readonly and indexed mutation, sink use from a borrowed
receiver, use after sink, and a borrowed view surviving mutation.

Stage0 boundaries represented here:

- `values[0].change()` cannot call an inout dynamic receiver (E0014).
- An unused Drop implementation still prevents `Vec[Box[I]].clone()` (U0001):
  cloneability considers every implementation of I in the program.
- Cloned dynamic values are mutated through a named optional owner in
  `run_clone_containers.yv`; modifying a binding directly from `copy.pop()` is
  outside stage0's supported temporary-pattern mutation contract.

The private oracle record, manifest fragment, frozen hashes, and candidate
comparison tool are in `compiler/target/interface72-fixtures/`. `compare.py`
accepts a compiler path followed by optional fixture ids or stems, so targeted
rechecks do not require another full batch pass.

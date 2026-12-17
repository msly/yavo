# YV-D22: reject comparison of boxed interface values before C emission

D22 starts at `8874d59` (D21 integration), not the `http-inline`
experiment. `repro/compare-{eq,ne}.yv` preserve the original two failing
HTTP expressions. Do **not** execute them; they are compiler fixtures.
The minimal `Box[I]` cases need no HTTP, allocation on the run path, or
fixture setup to expose the front-end/backend discrepancy.

## Rule and scope

The closed implicit-operation list and comparison protocols in
[semantics §8 K1/K2](../../docs/semantics.md#8-隐式操作白名单与比较协议)
give built-in comparison to specific types, and explicit named
concrete types can supply Eq/Ord implementations. Erasing a concrete
value into `Box[Interface]` does not carry an equality or ordering
witness. Even if its hidden concrete type implements a comparison
protocol, the erased box itself does not. We introduce neither pointer
identity nor byte-wise equality. Interface methods that explicitly
return comparable values still work. Existing concrete `Box[T]`,
primitive, string and concrete-protocol behavior is unchanged by this
narrow fix.

Previously the shared comparison path fell through and emitted C
comparison of two erased interface records, which a C compiler rejects.
D22 checks the resolved erased `Dyn` type on that shared path and emits
`E0501` at the comparison operator with the message
`Box[Interface] does not implement Eq or Ord`. The guard covers
`==`, `!=`, `<`, `<=`, `>`, `>=`, including a nested field or a used
generic instantiation. It does not change mixed-type or privacy
diagnostic precedence by accepting previously invalid operands.

## Offline verification

Use a locally installed locked Zig 0.17.1 and private scratch on a mount
that stays above 3 GB and 150,000 available inodes after peak growth.
Put Zig caches and `TMPDIR` there, and configure `YAVO_HOME` for that
Zig. To bootstrap the exact committed seed once, use
`python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$SCRATCH/seed"`.
Set `NEW` to that compiler and `OLD` to the exact D21 integration
compiler. `D20` is the verified D20 executable for the privacy controls, which intentionally expect D20 to reject the new marker. The compiler paths and scratch should be absolute. See the
reproduction, differential and native harness directories for
focused acceptance. The old controls are compiled for diagnosis, not
executed if invalid.

```sh
python3 -B experiments/yv-d22-compare/corpus.py --old "$OLD" --new "$NEW" \
  --scratch "$SCRATCH" > "$SCRATCH/d22-corpus.jsonl"
python3 -B experiments/yv-d21-fields/verify/check.py "$D20" "$NEW" --scratch "$SCRATCH"
python3 -B experiments/yv-d20-http/negative/check.py "$NEW"
```

The corpus run streams frozen source, compares diagnostics and generated
C, and does not build or execute the frozen applications. It is not a
Full run.

Focused runners (the native gate calls the real Zig-backed `yavo build`):

```sh
python3 -B experiments/yv-d22-compare/verify/check.py "$OLD" "$NEW" --scratch "$SCRATCH"
python3 -B experiments/yv-d22-compare/native/check.py "$OLD" "$NEW" --scratch "$SCRATCH"
```

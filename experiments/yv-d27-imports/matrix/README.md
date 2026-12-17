# D27: test real module collisions, not an inaccessible field

At the repository root, run the historical source, then the minimal
collision. Both checks reject, but **for different reasons**:

```sh
P=experiments/yv-d27-imports/matrix
"$D27" check experiments/yv-d23-input/compat/two-imports.yv --json
"$D27" check "$P/collision.yv" --json
```

The D23 fixture exposed an ambiguity only when the first prototype also
exported `OwnedInput`. The current `std/input` does not export that name. The original fails at
6:41 because `Input.offset` is now private; replacing only `r.offset` by
`0` gives a working control with the old `other.yv`. The small new
[collision](collision.yv) instead imports two types that actually exist:
the move-only `input.Input` and [other.Input](other.yv). On line 5 the
annotation is ambiguous even though the right-hand side is qualified.

Correct code uses one of these two pairs, **not** mismatched nominal types:

```yavo
let _a: input.Input = input.stdin()
let b: other.Input = other.stdin()
println(b.n)
```

The unqualified `stdin()` does not implicitly search imports. Local types and
functions are visible by short name; a local variable with the same name as
a module shadows its *value* receiver, so avoid `let other = ...` when you
still want to call `other.stdin()`. The type namespace stays separate.
Private fields cannot be read by substituting a same-named public type.
Qualify generic arguments and constructors independently, for example
`other.Carrier[peer.Input]`. Import order must not settle a collision.
Runtime built-in errors such as `fs.ReadError` and `io.ReadError` already
require qualification; they are not ordinary imported source declarations.

## Reproduce

Use the repository root with a fresh private scratch directory `OUT`,
the pinned Zig compiler already installed offline and private compiler
cache directories. `D26` and `D27` are absolute compiler paths. Keep the
requested disk/inode reserve above expected scratch growth. Do not use
Python `-O`; the fixture checks its assertions are enabled.

```sh
set -eu
P=experiments/yv-d27-imports/matrix
python3 -B "$P/check.py" "$D26" --scratch "$OUT" >"$OUT/before.json"
python3 -B "$P/check.py" "$D27" --scratch "$OUT" --require-hints >"$OUT/after.json"
python3 -B "$P/compare.py" "$OUT/before.json" "$OUT/after.json"
```

The 50 entries are two D23 controls plus 24 programs in both import
orders. All run `check`, `check --json`, `emit-c` and `build --release`.
For the 35 rejections, the latter two must report the same frontend
diagnostic and create no output. Each of the 15 successes must also
execute with exact stdout and no stderr. For an independent optional
cross-check, append `--cc` to either invocation of `check.py` to compile
**only the successful cases** with host C and the live-allocation guard
instead of the normal backend. Negative cases always exercise the native
build command. The comparison allows the sorted suffix on ten ambiguity
diagnostics only; it also checks equal source identity, diagnostic code,
span, message prefix, and identical generated C and runtime results.

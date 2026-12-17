# D28: an inference fallback from already resolved module signatures

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

D27 (`f9d23e0`) was able to resolve `foo.len()` when used alone or with
an explicit type argument. A nested inference query instead saw the
shared method-call syntax and guessed the builtin `len` result
(`int`) before the real call returned `bool`. For an ordinary name
such as `foo.answer()`, that query previously had no type at all.
The historical [D27 limits](../yv-d27-imports/limits.py) fixture is not
edited; running it with D27 on both sides reproduces the old behavior.

With a nearby `foo.yv` exporting `pub fn len() -> bool { return true }`:

```yavo
use foo
fn id[T](x: T) -> T { return x }
fn main() {
    println(id(foo.len()))
}
```

This now prints `true`. Explicit `id[bool](foo.len())` and an
intermediate local still work.

## Compatibility boundary

The original inference pass still runs **first**, unchanged. A fallback
is eligible only for an inferred, free function with one unbounded
generic parameter and exact call arity. Evidence is from already
registered signatures of unshadowed public ordinary module functions
with **zero parameters**, not from evaluating their bodies or from
checking the arguments twice. The supported outer parameters are direct
`T`, not containers, inout or callbacks.

- If the original pass left `T` unbound, every argument must contribute
  an eligible, identical result type. Conflicting or unavailable hints
  keep the original inference error. If the original pass guessed a
  builtin-shaped type, reconsider only a single-argument call. Keep
  valid conversions: e.g. `foo.trim()` can still bind `T = str` when
  an owned `String` is accepted as a view.
- Existing multi-argument bindings win: `pick(z, foo.number())` and the
  opposite order still infer `?int` from the typed optional `z`.
  The caller can still wrap the returned `int`. The same rule protects
  the prior vector-to-slice path.
- Imported generic calls, apparent method receivers shadowed by local
  values or type names, unit/borrowed results, private or missing
  functions, and nonzero inner arity do not gain new inference behavior.
  Use the explicit type or a typed local for unsupported shapes.
- The regular call path still does the actual resolution, moves,
  borrowing, coercions and cleanup. Two effectful zero-arg calls may
  supply matching types, but they still run once each, left before right.

A wider preliminary candidate was rejected: with
`pub fn len(x: int) -> str of static` and `id(diag.len(missing()))`,
it reported the borrowed generic signature error before the original
unknown inner function error E0010. The final zero-arg rule leaves
that original error first. The rejected compiler is not in this branch.

This patch does not change [D27 imports](../yv-d27-imports/README.md),
explicit generic syntax, general expression inference, or the type
checker’s ownership rules.

## Offline verification

Run from the checkout root with the local, locked Zig already present.
`D27` is the exact baseline compiler. Give `OUT` enough space to
remain above 3 GB and 150,000 free inodes after projected growth;
set `TMPDIR` and both Zig cache locations inside that private space.

```sh
set -eu
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$OUT/seed"
D28="$OUT/seed/yavo"
p=experiments/yv-d28-inference
python3 -B experiments/yv-d27-imports/limits.py "$D27" "$D27" --scratch "$OUT"
python3 -B "$p/matrix/check.py" "$D27" "$D28" --scratch "$OUT"
python3 -B "$p/corpus.py" "$D27" "$D28" --scratch "$OUT"
```

The matrix compares plain check, JSON, emit-c and the actual driver;
successful programs execute and compare stdout. With `--cc` the
positive executables are built from emitted C with the runtime
allocation counter. The Linux instrumented arm uses GCC with
`-O1 -g -fno-pie -no-pie -fno-omit-frame-pointer -fsanitize=address,undefined`
and `ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1`.
Negative cases still exercise the driver. LeakSanitizer and Full are
not claimed.

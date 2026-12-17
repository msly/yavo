# D31: stop before adding another inference heuristic

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Baseline: `f683cbc`. Production compiler sources, seed and standard
library are unchanged. This batch ships executable evidence, including
one **rejected** reuse experiment, and a design for sharing the real
resolver. It does not introduce a second expression type checker.

## Decision and proof

The D29 frozen gate still passes 25/25 old legal programs (44/44 with
controls). The unmodified, broader D30 promotion gate remains
**failed**: 10/21 old legal inputs pass with the generic overlay,
and 10/14 original diagnostics survive unchanged. Both D30 audit JSON
receipts were reproduced byte for byte. Neither a successful explicit
control nor an exit-1 reproduction is a library migration pass.

There are three separate constraints:

1. **Context.** `none ?? seq[0..3]` works in the existing typed call
   and with its explicit generic equivalent, but not as an untyped
   pre-evaluated local. The right-hand expression must remain lazy.
2. **Authority.** Receiver selection and actual invocation do not always
   resolve the same target. In the same-name collision, a static type
   method wins in the actual invocation, while the receiver helper
   checks the module earlier. Reusing that helper without reconciling
   dispatch changes which function is selected.
3. **Error ordering.** The [disposable compiler probe](probe/check.py)
   reuses `receiverType` for the sequence argument. On
   [this two-argument example](probe/inferred.yv), normal concrete
   argument checking finds `missing()` (E0010) in the first argument.
   The experiment specializes the second argument during lookup and
   instead reports its unsatisfied Copy bound (E0001). Plain check,
   JSON and emitted-C rejection controls confirm there is no usable
   executable. The experiment modifies a private source copy only,
   does not update a seed and is not a compiler change in this branch.

[Architecture plan](architecture.md): share target selection first,
then add a type result or symbolic substitution that can say
“unresolved” without mutating the registry or emitting an error, then
commit the resolved call at the original ordered checking point.
This is a cross-phase change, not a patch for one more AST shape.
Until it passes the old and extended gates, do not migrate `std/iter`.

## Verify offline

Use the pinned D30 executable (or build it from this unchanged seed
with the locked Zig), a private scratch directory, and the existing
D29/D30 inputs. Leave at least 3 GB and 150,000 free inodes after
projected growth; use private TMPDIR and Zig cache paths.

```sh
set -eu
P=experiments/yv-d31-inference
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$OUT/seed"
cmp "$D30" "$OUT/seed/yavo"
python3 -B "$P/probe/check.py" "$D30" --scratch "$OUT"
rc=0
python3 -B "$P/counterexamples/probe.py" "$D30" --scratch "$OUT" > "$OUT/counterexamples.json" || rc=$?
test "$rc" -eq 1
python3 -B experiments/yv-d30-slice/frozen/check.py "$OLD" "$D30" --scratch "$OUT" --mode overlay --driver
python3 -B experiments/yv-d30-slice/corpus.py "$OLD" "$D30" --scratch "$OUT"
python3 -B experiments/yv-d29-iter/offline_gate.py migration-check "$D30" --sanitize-cc gcc
```

`OLD` is the D28 compiler kept by D29 integration. See
[archive identity and original exit statuses](gate/README.md) and
[effects and allocator controls](runtime/README.md).
D28 behavior and the old corpus are compared against historical
**different** compiler binaries, not counted as a D31-vs-itself
differential. The compiler remains unchanged; Full was not rerun.

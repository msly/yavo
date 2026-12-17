# D31: where a reusable type result is missing

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Source audit at `f683cbc827694ad02bc75efcb80ca7d09202b746`. **Stop before
changing inference or the library.** The generic signature is a test
overlay only. The production `[]int` API accepts the old legal inputs.

## Reproduce the distinction

Use the original [fixture generator](../yv-d30-slice/audit/check.py), not a
rewritten oracle. `OLD` is the D28 compiler retained by D29 integration; `D30` is the pinned D30 compiler.
`OUT` is an existing private scratch directory with the agreed growth
budget. This invocation needs no Zig build. A migration failure is **not**
a passing exit code.

```sh
p=experiments/yv-d30-slice/audit
python3 -B "$p/check.py" "$OLD" "$D30" --scratch "$OUT" --migration > "$OUT/d31-audit.json"
```

Compare `cases.<name>.old`, `.inferred`, and `.explicit`: same expression,
respectively original library, generic overlay, and explicit outer type
argument on the overlay. The [D30 record](../yv-d30-slice/results/linux-x64.json)
lists 10/21 restored and the following residuals. An explicit control
succeeding isolates inference; it is **not** a caller migration.

| Residuals | Witness | Missing fact before normal argument checking |
| --- | --- | --- |
| optional-local, optional-call, nested-window | `a ?? src`, `maker.view(seq) ?? src`, `iter.nextAdjacent(seq, &pos) ?? src` | The inner type of a definite Optional, possibly returned by the very generic being inferred. In the third case evaluating the operand also advances the cursor. |
| static, type-named-like-import | `Table.get(seq)`, `maker.borrow(seq)` with imported type `maker` | Distinguish an actual static member from an unrelated same-spelled type or a module function. |
| tuple-field | `t.0[0..2]` | The ordinary field query knows tuple projection, but the separate read-only place walk doesn't. |
| generic-owner | `t.window()` on `Table[int]` | The receiver supplies the method environment; the declaration alone is not an ordinary instance. |
| fixed-result, explicit-two, explicit-bounded, generic-nested | `head[int](seq)`, `say[int,bool](seq,true)`, `say[int](seq)` with Copy, `say(vals)` for `[]Vec[T]` | Resolve a result under the actual substitution, not by assuming one free type parameter in both input and output. |

The four masked errors are a distinct contract. `box.data[0..2]` (private),
`maker.hidden(seq)` and `maker.missing(seq)` must recover E0010 at the
original token. `duet(seq,[false])` must report conflicting inner arguments,
**not** inability to infer the outer argument. Both are E0001; compare
the complete diagnostic and plain text. A query returning just a type or
Unknown loses this distinction.

## Why existing helpers cannot simply be wired together

Line references below are to [codegen.yv](../../selfhost/codegen.yv) and
[types.yv](../../selfhost/types.yv) at the pinned revision.

1. `userCall` (2505) prepares the concrete signature **before** calling
   `checkedCall` (2639). `prepareFunction` (2403) does old peek/unification,
   the D28 qualified fallback, then D30's unbound sequence fallback. It
   fails on an unbound parameter before the checked expression has
   produced a `Value.ty`. There is no previously checked operand result
   here to cache. The allocation trace in `emitHint` (5275) is optional
   and populated after lowering, not a type map.
2. `receiverType` (3691) is for receiver selection. Neither slice nor
   coalescing has a result rule there or in its `peekType` fallback (2107).
   More importantly, `methodResultType` (3558) checks a module *before*
   a same-named type, while `methodValue` (3803–3878) checks static
   members/enum and integer wrapping *before* module lookup. Replacing
   D30's conservative skip with this query can select a different callee.
3. “No C, loans or moves” does not mean “safe to speculate”.
   `receiverType` / `methodResultType` can call `prepareFunction` or
   `prepareMethodInstance` (9429). `registerFunctionInstance` (2049)
   checks bounds and the 4096-instance/128-depth budgets, binds an
   environment, reserves indices used in emitted C, resolves types and
   validates borrow sources. `types.resolveIn` (1917) finishes concrete
   types. Even read-only `types.lookup` / `qualifiedType` / `fieldIndex`
   (1346–1399) can call `lexer.fail`. Looking up *only* existing generic
   instances via `findFunctionInstance` (2018) instead would make success
   depend on whether another call happened to specialize the producer first.
4. `coalesceValue` (4613) lifts expected context, takes the left value,
   emits conditional RHS code and joins move and borrow state.
   `sliceValue` (6379) evaluates bounds under locks. `checkedCall`
   (2639–2853) uses the resolved parameter and result to reserve a
   receiver, perform contextual conversion, track storage provenance
   and lock earlier arguments. Evaluating an unresolved argument early,
   even once and caching it, bypasses that ordering and context. Evaluating
   it twice additionally duplicates side effects. Cloning the generator
   cannot defer fatal diagnostics or isolate registry changes.

## One shared boundary to design next (not implemented)

Split **resolution** from **commit** in the existing checker. Do not build
a second expression interpreter alongside it.

1. Extract one shared callee/field selection operation from the actual
   checked path. It returns a source identity plus receiver environment,
   unresolved context, or a deferred failure with its original token and
   reason. It must not emit a diagnostic in probe mode. Lock in dispatch
   precedence using two controls: imported type with no matching member
   vs. imported type with a matching static member and a module export
   returning a different type. Keep local shadowing and private access.
2. Represent a resolved result as a reference to a concrete type **or**
   a type expression with a local substitution, not a new registry entry.
   Share substitution and shape projection with normal signature resolution.
   Preserve the existing first pass and D28 successful bindings; consult
   evidence only when the slot remains unbound. A context-dependent or
   cyclic request stays unresolved. A prior specialization must not
   change the answer. No budget charge, interning, C, origin, move, or lock
   is permitted from this query. Assert registry and generator snapshots
   are unchanged on success, unavailable evidence, and failure.
3. Commit a plan only at its ordinary checking point. Keep the existing
   context, source-order checks and short-circuit lowering. A deferred
   failure is **not** permission to report a later operand's error before
   an earlier failing argument. Exercise both orders with an unknown call
   and a private field; preserve the [D28](../yv-d28-inference/README.md)
   `id(diag.len(missing()))` priority, optional coercions in both argument
   orders, and String-to-str. Count cursor advances and use non-Copy
   borrowed elements to check evaluation, provenance and allocation.

These changes cross lookup, signature substitution, expression checking
and diagnostic scheduling. A one-off predicate for Optional, static
methods or generic arity would leave the same split in place. Keep the
existing compiler and stdlib until the original 25/25 and independent
21/21, all original errors, non-int borrowing and allocation, D28, real
migration, self-host fixed point and old-corpus gates all hold together.

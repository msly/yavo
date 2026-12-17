# D30: infer sequence elements without changing the library contract

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Baseline: D29 integration `6b649c0`. D29's generic
`nextAdjacent` experiment `a0366d3` is **not** merged here.
This branch keeps the compiler improvement only.

## The compiler change

The normal inference pass runs first. New evidence can fill only a
still-unbound, single, unconstrained type parameter in a direct `[]T`
formal of a correctly applied free generic function. Multiple such
formals must agree. This does not rebind optional, text, or slice
coercions already selected by the original pass.

The compiler reads a known place/slice or an already-declared sequence
result. It can project an element from `[]U` / `Vec[U]` in simple
single-parameter, unbounded generic producers without instantiating or
evaluating them. It does not speculatively run the frontend call checker,
guess a function from its name, clone any input, or attach borrow
origins to the inferred hint. Normal evaluation, arity, visibility,
bounds, borrow provenance and escaping checks still run in the original
path. The old D28 fallback for bare `T` is a separate path.

## The library decision

The [frozen D29 input](frozen/README.md) records **25** previously
legal entry points; 11 broke under the D29 generic signature. They
include direct/parenthesized/nested slices (3), qualified borrowed
returns (3), local generic borrowed returns (3), and discarded
temporary Vec results (2). The historical candidate remains a
negative control: 14/25, exit 2. D30 with the original int
stdlib passes all 44 frozen entries (25 legal and 19 controls).
Using D30 with the **temporary** D29 generic module, all 25 old legal
entries and all 44 frozen entries pass from native `yavo build --release`.
This restores the original inputs without inserting explicit type
arguments into them.

The independent [adversarial gate](audit/check.py) prevents a false
merge. Its 21 additional old legal inputs include **11** that still
fail generic migration: three optional coalescing forms, a static method,
a type sharing an import's spelling, a tuple field, a generic owner's
method, and generic producers with a fixed result, two parameters,
constraints or nested elements. For example, the existing
int API compiles `iter.nextAdjacent(maybeSlice ?? knownSlice, &pos)`
with both operands correctly typed; the generic overlay still fails
E0001. Four error fixtures also lose their more specific diagnostic
under the overlay (private member, private/missing export, and
generic conflict). The compiler-only gate preserves them. The
promotion gate's exit 1 is intentional evidence **against** the
library migration. Broadening inference to these remaining forms
needs separate compatibility work; no assumption that 25/25 means
all old sources are safe.

## Reproduce offline

Use a local checkout, an existing private scratch directory `OUT` and
the locked Zig. Keep at least 3 GB and 150,000 inodes free after
expected growth. Place all temp/helper paths and Zig caches inside
the appropriate private mount. `D28` is the D28 compiler (unchanged
at D29 integration); `D30` is the compiled D30 seed.

```sh
set -eu
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$OUT/seed"
D30="$OUT/seed/yavo"
p=experiments/yv-d30-slice
python3 -B "$p/corpus.py" "$D28" "$D30" --scratch "$OUT"
python3 -B "$p/frozen/check.py" "$D28" "$D30" --scratch "$OUT" --mode control
python3 -B "$p/frozen/check.py" "$D28" "$D30" --scratch "$OUT" --mode overlay --driver
python3 -B "$p/overlay_alloc.py" "$D30" --scratch "$OUT"
python3 -B experiments/yv-d29-iter/offline_gate.py migration-check "$D30" --sanitize-cc gcc
# Reproduce the complete promotion blocker; read JSON even on the expected exit 1.
python3 -B "$p/audit/check.py" "$D28" "$D30" --scratch "$OUT" --migration --cc gcc > audit.json
```

The old D29 archive is distributed separately as an unchanged copy in
the D30 evidence zip and can also be pinned using `--archive PATH` on
the frozen gate. The temporary overlay uses the exact D29 generic
module bytes, not the production standard library. The allocation
measurement covers the borrowed walk, not data construction.
LeakSanitizer is not claimed under ptrace, and Full is not repeated.

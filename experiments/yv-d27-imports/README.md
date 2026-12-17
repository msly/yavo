# D27: import names and useful ambiguity diagnostics

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Baseline: D26 `444fba6`. See the shipped [compatibility promise](../../docs/v0.6.0-compatibility.md#22-源码和基础库),
[contract](../../docs/stdlib_contract.md) and [cheatsheet](../../docs/cheatsheet.md).
The diagnostic code, file and span are retained. This is not new import
syntax, a new public API, or a change to name binding.

## What the original case actually tests

The [D23 fixture](../yv-d23-input/compat/two-imports.yv) stays unchanged.
Today its imported user type `OwnedInput` still resolves. Its old
`r.offset` access fails at line 6, column 41 because D25 made the field
private. The neutral descendant changes only `r.offset` to `0` and
continues to compile. Neither observation makes `OwnedInput` public
again or reintroduces a second input module.

The [new minimized collision](matrix/collision.yv) uses the real
`std/input.Input` and a user module exporting `other.Input`, using
no private fields. Check the bare type to see:

```text
E0010: type 'Input' is ambiguous; qualify it with its module name; candidates: 'input.Input', 'other.Input'
```

For example:

```yavo
use std/input
use other

fn main() {
    let _a: input.Input = input.stdin()
    let b: other.Input = other.stdin()
    println(b.n)
}
```

Name binding is unchanged: the local type wins first; a bare type
from one eligible import is accepted; multiple imported declarations
are ambiguous in either import order. Candidates are qualified with
the actual aliases and sorted by spelling, not priority. Cross-module
functions are qualified (`input.stdin()` vs. `other.stdin()`);
unqualified calls do not search all imports. Type and value scopes are
separate: a local value named like an import can shadow a function
receiver without changing the corresponding qualified type annotation.
Prefer a different local name. A qualified constructor, generic
instantiation or external field access still respects private fields.

Some qualified built-in types, e.g. `fs.ReadError` and `io.ReadError`,
are available only under their qualified spellings. Mixing two distinct
nominal types is still rejected even if they have the same short name.
The E0001 type-mismatch formatter can still show short names on both
sides; that is not an ambiguity in resolution.

**Generic inference boundary.** Direct qualified function calls and
explicit generic arguments work. A nested call such as `id(foo.len())`
can still hit the existing argument-inference heuristic. Use
`id[bool](foo.len())` or bind the result first. `limits.py` also freezes
an existing successful optional-coercion call; broadly enabling
inference for all module calls would risk changing it. D27 does not
change generic inference or normalize all E0001 diagnostics.

## Offline verification

Run in a checkout with D26 Git objects and the locally locked Zig.
`D26` and `D27` refer to exact embedded compiler executables. Put
`TMPDIR` and both Zig caches under ample private scratch; leave at
least 3 GB and 150,000 inodes free after projected growth.

```sh
set -eu
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$OUT/seed"
D27="$OUT/seed/yavo"
p=experiments/yv-d27-imports
python3 -B "$p/matrix/check.py" "$D27" --scratch "$OUT" --require-hints
python3 -B "$p/corpus.py" "$D26" "$D27" --scratch "$OUT"
python3 -B "$p/limits.py" "$D26" "$D27" --scratch "$OUT"
```

The matrix exercises plain `check`, JSON, `emit-c`, the native driver
and runtime output. The corpus reads frozen D26 sources directly from
Git and checks text, JSON and the C bytes for successful cases with
a small rolling scratch directory; it does not run Full.

The [Base64/CSV fixture repair](base64/README.md) is separate and
only changes test code. Its original D26 failure and archived baseline
sources are preserved and independently replayed.

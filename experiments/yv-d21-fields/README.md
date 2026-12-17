# YV-D21: opt-in struct field privacy

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

This local experiment is based on `f1190a0`. The existing v0.6
compatibility policy promises that adding an optional facility does not
reinterpret working source; this experiment does not expand that
stable surface. Before this change, D20 verified that a nested private
nominal type did not protect its fields. D20 therefore hid raw TCP
tokens behind private interface Boxes.

```yavo
pub struct Pair {
    private token: int
    label: String
}
```

- `private` is contextual only before a struct field *name*. It is not a
  lexer keyword. `private: int` is an ordinary field named `private`;
  unmarked declarations still have their previous access.
- A private field can be accessed in the module/file that defines its
  struct. Public methods and factories in that file can still implement
  controlled operations. Outside that module field read/write, borrowing,
  projection via aliases or containers, and field initialization are
  denied with a source diagnostic. A struct containing a private field
  cannot be constructed externally, including by omitting that field if
  it has a default or is optional. Call a factory instead.
- A generic instantiation retains the struct definition's module.
  A generic *function* uses the source of its field expression, not the
  caller. It does not transfer permissions to an importing module.
- This is source-level encapsulation, not a reflection or ABI guarantee.
  Moves, borrowing and Drop are still enforced independently. Tuple and
  enum patterns keep their old behavior; this does not add struct
  destructuring, private methods or an access-control modifier elsewhere.

## D20 compatibility line

D20 actually permits access to the public `.state` Box and exchange of
two same-kind states, and its positive suite pins both. The integration
branch therefore keeps D20's `std/http` unchanged. The separately named
HTTP experiment uses a private raw field to eliminate the wrapper Box;
this is an incompatible representation experiment, not a change to
the shipped API. Test it using the same D21 compiler as a local source
module; that avoids a second selfhost build. Do not mistake this for a
qualification of an embedded experimental standard library.

## Offline checks

Use locally installed Zig 0.17.1 and a dedicated scratch mount with
room for the run in addition to 3 GB and 150,000 free inodes. Set
`TMPDIR`, `ZIG_GLOBAL_CACHE_DIR`, and `ZIG_LOCAL_CACHE_DIR` there; use the
local Zig in `YAVO_HOME`. Build the committed D21 seed once:

```sh
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$SCRATCH/seed"
```

The targeted checks in `verify/` exercise the new grammar and privacy.
The corpus comparator streams old Git test sources through bounded
scratch; it is not a Full build or an execution of the frozen apps.
D20 Full was ordered separately on the supervisor side and is not
rerun here.

With `OLD` and `NEW` pointing at the exact D20 and D21 executables:

```sh
python3 -B experiments/yv-d21-fields/verify/check.py "$OLD" "$NEW" --scratch "$SCRATCH"
python3 -B experiments/yv-d21-fields/corpus.py --old "$OLD" --new "$NEW" \
  --scratch "$SCRATCH" > "$SCRATCH/corpus.jsonl"
python3 -B experiments/yv-d20-http/negative/check.py "$NEW"
```

The compiler now gates name-based access through the same Registry check
for field type lookup, field value emission and mutable/borrowed places.
Constructor names undergo the same lookup and an omitted-field check.
The check uses the byte token's original module identity even under
monomorphization, not the call site. Uninstantiated generic bodies keep
the existing checking regime; do not interpret the assertion as
forcing the compilation of every possible generic instantiation.

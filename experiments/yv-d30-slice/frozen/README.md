# D30: frozen callers

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

`cases.jsonl` preserves the exact **unmodified** source of each of D29's
44 probes, in order, with source SHA-256, original C hash (when accepted)
and diagnostic codes for the original, generic and explicit outer-call
arms. `maker.yv` is byte-for-byte the D29 module. To verify the projection
against the original archive, pass `--archive /path/to/evidence/impl/embedded.json`
(SHA-256 `74a3e84d99d0c8f6bfdb5c9c87b5ce8e3ccd3c99bddca158111f159417e2ac94`).
The archive is not required for offline replay.

Of 25 originally legal calls, 14 still worked on D29's generic candidate.
The other 11 all failed with E0001:

| Structural evidence | Frozen names |
| --- | --- |
| Direct slice (3) | `seq[0..3]`, `(seq[0..3])`, `wrapper seq[0..seq.len()]` |
| Qualified borrowed return (3) | `maker.from(seq)`, `maker.via[int](seq)`, `maker.via(seq)` |
| Local generic borrowed return (3) | `reflect[int](seq)`, `reflect(seq)`, `wrapper reflect[T](seq)` |
| Temporary vector, result discarded (2) | `drop maker.make()`, `drop produce[int]()` |

The other 19 probes are **not** counted in the 25: 6 new str/String
successes and 13 required rejections. In particular, retaining views of
`maker.make()` and `produce[int]()` must still be rejected with E0305 once
inference succeeds; D29's generic candidate masked both errors with
E0001. Unresolved unqualified imports must still fail (outer inference
E0001 or name lookup E0010). No positive is rewritten to supply an
explicit outer type argument.

From the repo root, use separate compiler binaries: OLD is the int
version at 6b649c0, FRONT the compiler-only fix, and FINAL the proposed
embedded generic version. OUT is an existing private scratch directory.
Run the last command only if there is a final embedded candidate.

```sh
set -eu
p=experiments/yv-d30-slice/frozen/check.py
python3 -B "$p" "$OLD" "$FRONT" --mode control --scratch "$OUT" > "$OUT/control.json"
python3 -B "$p" "$OLD" "$FRONT" --mode overlay --scratch "$OUT" > "$OUT/overlay.json"
python3 -B "$p" "$OLD" "$FINAL" --mode embedded --scratch "$OUT" > "$OUT/embedded.json"
```

Control requires unchanged text/JSON, C hashes and behavior. Overlay
changes **only** the test import on the new arm (`use std/iter` to
`use iter`) and verifies the imported module's digest against the full
a0366d3 source. Embedded uses the original imports on both sides.
Each run checks text, JSON, emit-c and actual execution. By default it
compiles emitted C with GCC and YV_ALLOC_CHECK; append `--driver` for
native `yavo build --release` instead (configure the locked Zig and
private caches first). Success requires exit 0. Exit 2 with a report
means regression, not acceptance; harness, budget and baseline errors
also fail. Replaying OLD against OLD with `--mode overlay` is a negative
control: 14/25 and exit 2, including 11 regressions and the 2 masked
borrow diagnostics above.

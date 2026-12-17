# Replay without changing the gate

D30's independent 35 cases are **not** the D29 25. Keep the original reference
compiler (the D28 binary used for D29 integration), the D30 audit, and
`6b649c0:std/iter.yv`. Only the audit's temporary module uses the generic
signature. Use a fresh, private output directory for each candidate. No std
source or embedded module is rewritten.

```sh
audit=experiments/yv-d30-slice/audit/check.py
export TMPDIR="$OUT"
# Record both statuses, including the failed D30 migration. Run without set -e.
python3 -B "$audit" "$OLD" "$D30" --scratch "$OUT" > "$OUT/audit-compiler.json"
echo "$?" > "$OUT/audit-compiler.exit"
python3 -B "$audit" "$OLD" "$D30" --scratch "$OUT" --migration --cc gcc > "$OUT/audit.json"
echo "$?" > "$OUT/audit.exit"
python3 -B experiments/yv-d31-inference/gate/freeze.py "$D30_ZIP" "$OUT" > "$OUT/frozen.json"
```

With the original binaries and D30 evidence ZIP the replay is byte-identical
to both archived JSON files. The freezer prints the per-input SHA256 manifest
only after checking that identity, then propagates the **failed migration
(exit 1)**; a mismatched receipt is not a successful run. The manifest hash is
`0493936592287ac78e1708063c58ce2f1dd2d583cd4d6df532ce0ee63f88d9a2`.
Compiler control exit 0 does not clear migration: the overlay restores only
10/21 successes and 10/14 exact original errors. The 21/21 explicit calls are
controls, not workarounds. GCC executes 21 original, 10 inferred, 21 explicit
programs with YV_ALLOC_CHECK; this checks execution, not allocation counts.

For a candidate, **do not** compare it to the failed result for identity.
Keep the same old compiler and run the unmodified gates in a separate directory:

```sh
export TMPDIR="$NEW_OUT"
python3 -B "$audit" "$OLD" "$NEW" --scratch "$NEW_OUT" > "$NEW_OUT/compiler.json" &&
python3 -B "$audit" "$OLD" "$NEW" --scratch "$NEW_OUT" --migration --cc gcc > "$NEW_OUT/migration.json"
```

Only exit 0 for both is sufficient here. Neither replaces the native D29,
borrow, allocation, old corpus, migration-check or bootstrap gates.

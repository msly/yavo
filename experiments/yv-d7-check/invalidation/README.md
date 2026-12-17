# Import invalidation and check-mode provenance (Linux)

Run in a checkout containing the frozen corpus. Pin OLD to the stock D6
compiler and NEW to the D7 candidate, not to an instrumented timing executable.
SRC is the candidate source tree with its matching generated seed. All three
arguments and the fresh report directory should be absolute paths.

```sh
set -eu
: "${OLD:?}" "${NEW:?}" "${SRC:?}" "${OUT:?}"
mkdir "$OUT"
D="$SRC/experiments/yv-d7-check/invalidation"
python3 -B "$D/check.py" "$OLD" "$NEW" --source "$SRC" > "$OUT/imports.json"
python3 -B "$D/compare-json.py" "$OLD" "$NEW" > "$OUT/check.json"
python3 -B tools/seed/diff_compilers.py --old "$OLD" --new "$NEW" > "$OUT/emit.json"
python3 - "$OUT/emit.json" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))
assert m["programs"] == 622
assert not any(m[k] for k in ("regression_count", "changed_rejection_count", "newly_accepted_count"))
PY
```

* Seven ordinary module states, including a diamond sharing a leaf, a
  dependency cycle and a repeated std import. A deliberately broken disk
  copy of std/args must not shadow the embedded version. Equal-length,
  equal-mtime changes to the leaf exercise two errors, changed code, then
  full restoration. Also checks a missing file and a symbolic link. For
  each state compare plain check, JSON check, both with --emit-c and direct
  emit-c. Assert actual module paths, byte spans, source hashes, no partial
  outputs, and matching generated C when successful.
* The embedded-source test runs the real generator in an isolated scratch
  tree. It changes two modules without changing size or mtime. **Before**
  regeneration, embed_std.py --check must fail but seed.py check can pass:
  the seed tracks selfhost/std_source.yv, not the individual std/*.yv.
  **After** regeneration the embedding matches and the old seed must fail.
  A single temporary cc -O0 witness compiler built from that altered tree
  diagnoses an error in a non-called function and a separate lexical error;
  an unrelated import still checks. Restoring disk sources restores freshness,
  not the already built witness. No compiler cache is fabricated or cleared.
  The witness is neither a shipped binary nor a substitute for a fixed point.
* The check-mode comparison rejects changes to the 622-file inventory and
  checks source digests before comparing status, stdout and stderr byte by
  byte (plain and JSON). The independent emit-c comparison also covers
  generated C. Its stock helper returns success on some diagnostic changes;
  the explicit assertion above closes that gap.
* Use --imports-only on check.py to skip the embedded mutation/witness build.
  Tests require Python without -O; temporary compiler generation requires
  a C17 compiler, a writable executable scratch filesystem with at least
  3.2 decimal GB available and a full matching compiler/stdlib source tree.

## Trial 1 observations

[Linux x86-64 receipt](round1-linux-x64.json): zero differences for all
622 original programs in each of plain check, JSON check and emit-c. 394
accepted, 228 rejected. The ordinary-module fixture passed all seven states
in all five modes. Source SHA and location checks use the bytes as loaded.

With newly generated intentionally malformed std modules a single witness
compiler correctly reported an unused function's unknown name at
`std/args.yv:49:12` (E0010), and a lexical error in `std/fmt.yv:10:17`
(E0020, UTF-8 bytes [429,430)). The first remains a **text** diagnostic
even under `--json`: selfhost excludes embedded EOF tokens from the project
manifest. The lexical failure occurs before that exclusion and carries a
JSON primary and module source hash. This test preserves the current
distinction; it does not claim to fix or unify the two reporting paths.

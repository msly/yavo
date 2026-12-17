# D8 independent compatibility gate (Linux)

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Run from the D8 checkout with absolute paths `Y7` (D7 compiler), `Y8`
(D8 candidate compiler) and the locked Zig 0.17.1 available offline.
`OLD` is a separate read-only reference checkout at
`258ca3fdc0f1bfa85c6516d5d349c0cae7653f92`. The gate checks hashes of
both old main files and **old** black-box suites. No network peer other
than the app's own loopback server is used.

```sh
set -eu
NEW=$PWD
V="$NEW/experiments/yv-d8-errors/verification"
B=$(mktemp -d)
export ZIG_GLOBAL_CACHE_DIR="$B/zig-global" ZIG_LOCAL_CACHE_DIR="$B/zig-local"
for arm in before after; do
  tree=$OLD
  if [ "$arm" = after ]; then tree=$NEW; fi
  (
    cd "$tree"
    "$Y7" build examples/ndjson-to-csv/main.yv --release -o "$B/$arm-ndjson"
    "$Y7" build examples/loopback-json/main.yv --release -o "$B/$arm-loop"
    for app in ndjson-to-csv loopback-json; do
      "$Y7" emit-c examples/"$app"/main.yv -o "$B/$arm-$app.d7.c"
      "$Y8" emit-c examples/"$app"/main.yv -o "$B/$arm-$app.d8.c"
      cmp "$B/$arm-$app.d7.c" "$B/$arm-$app.d8.c"
    done
  )
  python3 -Bu "$V/gate.py" --compiler "$Y7" --baseline "$OLD" --checkout "$tree" \
    --csv "$B/$arm-ndjson" --loop "$B/$arm-loop"
done
python3 -Bu "$V/gate.py" --compiler "$Y8" --baseline "$OLD" --checkout "$NEW" \
  --csv "$B/after-ndjson" --loop "$B/after-loop"

# Only with all other builds/qualification idle:
python3 -B "$V/measure.py" --before "$OLD" --after "$NEW" --compiler "$Y7" \
  --new-compiler "$Y8" --binaries "$B" > "$B/pairs.json"
```

Both Release arms use Y7 intentionally to isolate the source migration.
The selected `--compiler` controls the negative checks and emitted C for
the two sanitized probes, not the prebuilt CLI binaries. See `receipts.txt`
for the actual runs. The 60 + 12 original cases and 18 supplemental cases
check exact bytes and exits, including precedence and prefix lengths on
partial writes. Low fd limits are Linux-specific. The 256 exchanges test
accumulating leaks in one process, not every possible descriptor leak.
LeakSanitizer is disabled; both separate probes use ASan, UBSan and Yavo
allocation checks.

The timing harness discards one warm-up group per arm then alternates 24
pairs (AB, BA). It measures fresh-process elapsed time including pipes and
startup, **not** compiler-only CPU time. Check and real loopback queries use
groups of five; CSV uses one 8,192-row stream. Every stdout, stderr and exit
is checked outside the timer. Summaries use group medians; paired percent
is the median of 24 per-pair ratios, not the ratio of aggregate medians.
`source-check` holds Y7 fixed. `compiler-check` holds the migrated source
fixed. The raw nanoseconds retain outliers.

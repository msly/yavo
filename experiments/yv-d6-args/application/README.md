# D6 independent CLI parity and cost (Linux x86-64)

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

The frozen input generator and digest were recorded against the unmodified
`75bac541d20c4cfdadace989a12179d9b5e7ca6d` Release binaries before running
the D6 candidates. No external service or third-party jobs. Use Python 3,
the two local source trees, and an installed pinned Zig 0.17.1 in YAVO_HOME.
Use absolute paths and a fresh small scratch directory, not either checkout.

```sh
set -eu
: "${OLD:?D5 source}" "${NEW:?D6 source}" "${Y5:?D5 compiler}" "${Y6:?D6 compiler}" "${OUT:?scratch}"
export YAVO_NO_CACHE=1
tools="$NEW/experiments/yv-d6-args/application"
mkdir -p "$OUT/old" "$OUT/new"
for app in yv-search process-batch; do
  file="examples/$app/main.yv"
  (cd "$OLD"; "$Y5" emit-c "$file" -o "$OUT/$app.d5.c"; "$Y6" emit-c "$file" -o "$OUT/$app.d6.c")
  cmp "$OUT/$app.d5.c" "$OUT/$app.d6.c"
  (cd "$OLD"; "$Y5" build "$file" --release -o "$OUT/old/$app")
  (cd "$NEW"; "$Y6" build "$file" --release -o "$OUT/new/$app")
  python3 -B "$OLD/examples/$app/check.py" "$OUT/old/$app"
  python3 -B "$NEW/examples/$app/check.py" "$OUT/new/$app"
done
python3 -B "$tools/contract.py" "$OLD" "$OUT/old"
python3 -B "$tools/contract.py" "$NEW" "$OUT/new"
python3 -B "$tools/measure.py" "$Y6" "$OLD" "$NEW" "$OUT/old" "$OUT/new" --cpu 2 > "$OUT/measurement.json"
```

Select an allowed CPU or omit `--cpu 2` elsewhere. The D5 compiler cannot
import the new module. D6's compiler checked **both** source trees for timing;
the two compilers' generated C for each *old* CLI compared byte-identical.
The D5 compiler SHA-256 was
`1401c4a9b55addc4604f922055e80823bd4ce2dbc7230498a791cce36e914e16`.
Old yv-search and process-batch emitted C SHA-256, respectively:
`c902ddeccdc076d76adebb716d487c3f439147422b370d5ee546dd8fc38318d4`,
`ad20ee8968e0077ed06284c78cea8273cc72c840a50b1cce2fb4e95f7a607acb`.
D6 compiler, sources, executables and raw round means: [linux-x64.json](linux-x64.json).

Both Release pairs passed the original suites unchanged (67 search and 52
batch checks each). Additional frozen parity: search 109/109, batch 133/133;
234 cases compare exact argv, status, stdout and stderr through the same
UTF-8/JSON digest; 8 live child cases first verify a nonnegative integer
`elapsed_ms`, then replace just its digits by zero. No other normalization.
Includes alias duplicates, missing/range/lexical errors, option boundary,
literal child flags, command separators, budget, no launch on invalid input.

Parser nonblank noncomment lines in `run`, `badUsage`, `number` and
`validCommands` (when present, including braces, help and final dispatch):
search 47 → 26, batch 62 → 41. Combined 109 → 67 (−38.5%); including all
35 shared module code lines, 109 → 102. Binary sizes +176 B / +496 B.

Warm page cache, fresh processes, 3 warmups per arm, 12 alternating AB/BA
rounds, 7 checks or 32 executable launches per arm per round. Wall time
includes Python launch/wait overhead and output directed to /dev/null.
Median (MAD) of round means in ms:

| Path | yv-search D5 → D6 | process-batch D5 → D6 |
| --- | --- | --- |
| check | 3.466 (0.127) → 3.833 (0.362) | 4.842 (0.148) → 5.117 (0.232) |
| --help | 0.753 (0.033) → 0.752 (0.032) | 0.767 (0.027) → 0.775 (0.050) |
| duplicate jobs | 0.718 (0.036) → 0.708 (0.050) | 0.722 (0.022) → 0.706 (0.014) |

The check medians increased (+10.61% / +5.67%); noisy rounds (including
20 and 24 ms means) are retained. Both startup paths are within typical
variation, not evidence of a speedup. These measure CLI startup, not a scan
or child workload, and do not isolate internal parsing time.

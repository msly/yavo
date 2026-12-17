# D40: decouple root-key policy status from JSON errors

Source base: D39 `70077bca583ba47015409cb7912a6cb83e8c3920`. D36
`d73075351abdb4cd500ebe57f31b8d8beab7f2f9` is the old-path gate. The
search configuration, runtime changes and inference experiments are
not prerequisites.

D39 introduced an indirect `Result` return for key matching even when the
caller used the old permissive selector. In the actual Zig Release binary
both paths acquire a call-site status check, and escaped-key success clears
a 40-byte result slot. Samples support a slowdown in the surrounding
`valueEnd` (546 → 656 mapped PCs in the monotonic escaped-key trace), not
a claim about cycle counts or strict branches on every recursive call.
Allocation counts match revision to revision. Both revisions already
validate and then rescan escaped keys; D40 deliberately leaves that work
unchanged. See the evidence archive for original PCs, symbol mapping and
assembly.

D40 uses only a private three-state enum in the matching loop. The parser
constructs the existing error at the same key offset only when strict
policy requires it. Both modes still use the same parser and selection
loop. The stock Zig binary's lax path no longer passes an indirect Result
slot or checks it after either call. Value syntax still precedes key
policy, which precedes later members and trailing input. Public API,
duplicate request slots, NUL data and streaming cleanup are unchanged.

## Reproduce

Use D36, D39 and D40's matching self-host compilers and locked Zig 0.17.1.
For each, build the unchanged `examples/ndjson-to-csv/main.yv` using
`build --release` with the same relative paths, and save the binary before
changing arms. Set private `TMPDIR`, Zig caches and `W` with enough headroom.
If shallow, pass `--base-repo "$D36_REPO"` pointing to a local repository
containing D36.

```sh
python3 -B tools/seed/agent_api_index.py --check
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
"$CC40" build experiments/yv-d40-json/escaped-keys.yv --release -o "$W/escaped-keys"
"$W/escaped-keys"
"$CC40" build examples/json-config-check/main.yv --release -o "$W/json-config-check"
python3 -B examples/json-config-check/check.py "$W/json-config-check"
python3 -B experiments/yv-d39-json/sanitize-legacy.py "$CC40" --sanitize-cc gcc
python3 -B experiments/yv-d9-ndjson/verify/gate.py "$CLI40"
P=experiments/yv-d40-json/groups.py
python3 -B "$P" --base-repo "$D36_REPO" --work "$W" --counts "$CC36" "$CC39" "$CC40" --zig "$ZIG" > counts.json
# Finish any builds and test processes first; choose two available CPUs.
python3 -B "$P" --base-repo "$D36_REPO" --work "$W" --time "$CLI36" "$CLI39" "$CLI40" --cpu 8 --groups 24 > cpu8.json
python3 -B "$P" --base-repo "$D36_REPO" --work "$W" --time "$CLI36" "$CLI39" "$CLI40" --cpu 4 --groups 24 > cpu4.json
```

The original plain and escaped fixtures keep their D39 hashes and oracle.
The mixed fixture replays 12 actual D39 native-test/seed events with
ordinary and escaped key spellings and LF/CRLF. Seed events retain verified
labels, return status, elapsed time and digests; private argv and paths
are not copied. The replay deliberately repeats these real event payloads
for controlled load; it is not a service fleet performance claim.

## Decision: integrate locally

All three workloads passed the D36 gate on both pinned CPUs in the
24-group Linux experiment. D40 vs D36 paired median wall deltas:
plain −2.37% / +0.79%, escaped −3.76% / −3.83%, repo-log mixed
−2.65% / −0.43% (CPU 8 / CPU 4). D40 vs D39 escaped wall time fell by
7.09% / 3.68% in those groups. D39 vs D36 was slower by 1.30% / 0.20%
in this run; the earlier +7.96% / +7.41% receipts remain separate evidence
and are not being reclassified. All three arms produced identical output,
896 KiB peak RSS, and identical cumulative allocation request counts and
bytes under the allocation-only census.

D39's native, example, legacy JSON and NDJSON gates passed again, as did the
additional 20 byte-offset assertions in Release and ASan/UBSan. The index
and Linux compiler fixed point passed. This qualifies only the local
integration branch, not a new release, cross-platform CI or Full.

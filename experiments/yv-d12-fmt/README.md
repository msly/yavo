# YV-D12: formatter lifetime experiment

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Baseline: `44468057706257838d026118a34e664c126919ed` (D11).
This change is confined to the native formatter. Neither the normal compiler
driver nor the lexer/layout/grammar contract changes in the production patch.

- D11 already drops the first AST after full syntax parsing. The allocation
  profile shows that both token streams instead coexist with the second AST.
- After full input parsing and raw-token layout, byte-identical output reuses
  the already-validated syntax result. No formatted byte is written until
  validation succeeds. For changed bytes, both token streams are checked
  losslessly and the input stream is dropped before the second full parse.
  Parse errors still take precedence over formatter safety errors. The first
  parse's expression count reserves space for the second expression vector;
  that hint is neither an input limit nor a replacement for parsing.
- Batch mode retains only the argv-sized difference list. A failed member
  produces no partial stdout; file caps, error positions and statuses are
  unchanged.

Reproduction, including pinned Zig and scratch requirements:
[allocation profile](profile/profile-D11.md),
[paired measurements](perf/README.md),
[differential verifier](verification/README.md).
The Python/C helpers are test tooling only. The stable compiler is generated
with the exact revision's portable seed and locked Zig; use
`python3 -B selfhost/bootstrap.py --tier core --baseline "${HISTORICAL_BASE:?archival input not included}" --zig "$ZIG" --output "$OUT/core"`
and `python3 -B selfhost/bootstrap.py --tier full --zig "$ZIG" --output "$OUT/full"`
for independent offline qualification. Use a fresh output folder; budget at
least 9 GB of free disk space and retain a 3 GB floor.

# D17: Base64 decode hot path

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Baseline: `0b1438081cba600b65c57f99261ddb765bb04642` (D16). The public
Encoder/Decoder, CLI and error taxonomy stay unchanged. The ordinary
`std/base64` decoder uses two immutable inverse alphabets, and commits a
whole four-digit quantum only after validating every byte. Partial
quanta, pad bytes, and failed lookups use the scalar state machine in
the original order. Checked indexing and capacity/overflow checks
remain enabled. The original output reservation is retained.

## Reproduce offline

Use locally available locked Zig 0.17.1, work trees at the two commits,
and output/scratch paths with at least 3,000,000,000 bytes and 150,000
inodes remaining after the run's peak. Do not run qualification and
timing concurrently. Do not use the temporary fixture directory for
user files or evidence.

1. In each checkout, build using its committed seed:
   `python3 -B tools/seed/seed.py build --zig "$ZIG" --output "$BUILD"`.
   With that checkout's newly built `$BUILD/yavo`, run
   `yavo build examples/base64/main.yv --release -o "$CLI"`, choosing
   different absolute outputs per checkout. Configure the locked Zig in
   `YAVO_HOME`; direct `TMPDIR` and both Zig caches to scratch.
2. From D17 run `python3 -B experiments/yv-d17-base64/perf/paired.py --help`
   for the invocation. Pass the two Release CLIs and distinct usable
   CPU IDs. The runner uses D16's frozen 1/8/64 MiB inputs and SHA256s,
   1 warmup pair plus 8 retained pairs per mode/size/operation, no
   deleted outliers. It checks every result byte by length and SHA256.
3. See [independent regression](verify/README.md). Also run the unchanged
   `experiments/yv-d16-base64/verify/check.py` against D17 Debug and Release
   (use `--limited`) and a generated-C ASan/UBSan executable (omit
   `--limited`). Run `yavo test --json` from
   `examples/base64/native-tests` with each compiler.
4. In D17, `python3 -B tools/seed/seed.py check` and
   `python3 -B selfhost/bootstrap.py --tier core --baseline "${HISTORICAL_BASE:?archival input not included}" --zig "$ZIG" --output "$CORE"`.
   D16 Full is not repeated here.

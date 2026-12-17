# D27: observe the pipe after child exit

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

D26 reproduced a race in the Linux test fixture. A nonzero FIONREAD
sample can go stale while the decoder reads the last byte, rejects it
and exits. The active D14 helper now reads the count again on observed
exit. Unread data is still a failure. A drained fragment on this path
must also be an explicitly designated final fragment with the expected
status. The consumer checks still independently compare the actual
status, stdout prefix, stderr reason and byte offset. No decoder, CSV
algorithm, output oracle, recorded result or timeout was changed.

D16 pins the updated D14 helper. D17 pins the updated D16 driver; its
frozen D16 result hash is unchanged. Run at repository root on Linux,
without Python optimization, with scratch on a volume with room for
the run above the disk and inode floors. Use a fresh output path.

```sh
export TMPDIR="$SCRATCH"
python3 -B experiments/yv-d27-imports/base64/check.py "$BASE64" --scratch "$SCRATCH"
python3 -B experiments/yv-d16-base64/verify/check.py "$BASE64" "$SCRATCH/base64.json" --limited
python3 -B experiments/yv-d14-stream/verify/streams.py "$CSV" "$NDJSON" "$LIFETIME" --baseline "$D13_CSV"
```

The first command requires the D26 Git objects at `444fba6`. It stages
three hash-verified Python files from that commit inside scratch, not a
checkout. It runs the original D26 forced schedule on four real decoder
errors, then reuses its scheduler against the updated helper. Before
the fix all four must reproduce the stale-count failure; after the fix
the forced and ordinary paths must succeed without masking exceptions.
A separate reader exits 3 leaving one byte **unread**; others drain one
byte then exit with the wrong status or at a nonfinal fragment. All must
fail. A fourth, live nonreader must reach the original 10-second deadline.
These are Linux-only fixture checks. To replay the standalone historical
D26 script, run it in its original D26 tree with its original D14 and D16
dependencies, not against the newer helper.

# Offline Full for the public snapshot

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

The historical D13–D16 exact replay used private D15/D16 inputs, which are not distributed. This command checks the current public checkout, not a historical D16 binary. Use the repository-locked Zig.

```sh
df -B1 "$SCRATCH"
df -i "$SCRATCH"
mkdir -p "$SCRATCH/tmp" "$SCRATCH/zig-cache"
export TMPDIR="$SCRATCH/tmp" ZIG_GLOBAL_CACHE_DIR="$SCRATCH/zig-cache"
python3 -B selfhost/bootstrap.py --tier full --zig "$ZIG" --output "$SCRATCH/m1-full"
```

Require at least **9,000,000,000 bytes and 250,000 free inodes** on the
qualification mount at start; protect **3 GB and 150,000 free inodes**
throughout. These budgets use the D12 observed Core+Full peak of
5,137,395,712 bytes and 92,553 inodes plus the respective reserves and
preflight margin, not merely the size of the executable. Keep the work
directory intact until the official semantic and application replays
finish. On success check `m1-full/full-receipt.json`,
`m1-full/receipt.json` and
`m1-full/applications/receipt.json`.

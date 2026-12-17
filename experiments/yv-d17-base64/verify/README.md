# D17 decoding differential (Linux, test-only Python 3.11+)

This complements, not replaces, the unmodified D16 executable and native
suites. Use the D16 and D17 **Release CLI binaries**, not the Yavo compiler
itself. The D16 input policy and archived Release receipt are hash-pinned.
The Python reference accepts only exact standard-library round trips under
the chosen alphabet and padding policy. For invalid data it isolates whole
groups by regex and evaluates the first incomplete or exceptional group to
predict the visible decoded prefix, exit status, diagnostic class and
zero-based offset. It checks this rule against all 222 D16 decode fixture
expectations before launching the new cases.

```sh
set -eu
verify=experiments/yv-d17-base64/verify/differential.py
out=$(mktemp -d "$SCRATCH/d17-oracle.XXXXXXXX")
python3 -B "$verify" "$D16_CLI" "$out/d16.json.gz"
python3 -B "$verify" "$D17_CLI" "$out/d17.json.gz" --against "$out/d16.json.gz"
```

The frozen uncompressed JSON rows SHA256 is
`cb227ce36f6ff39585b114a24b609bb761c420140d8a41a146e03ad83ddbad76`.
Each gzip file contains rows of `[flags, case, input kind, forced split or
null, input SHA256, exit, stdout SHA256, stderr]`. Each invocation directly
compares all bytes to the oracle before recording a hash. The second also
requires identical ordered rows, including row count. Compare the rows
hash across hosts rather than the compression wrapper or executable.

All four modes each get 1,306 invocations:

* 256 possible octets in each of four positions in a quartet between good
  groups, including opposite-alphabet digits, NUL, high bytes and padding.
* 128 deterministic SHAKE-256 mutations with multiple potential faults.
* 66 byte substitutions around offsets 65,536 and 131,072, plus 56 tail
  cases on either side of those boundaries, all via regular files.
* 32 paused pipe cases using D14's pinned helper. The test waits for the
  first write to drain, reads the complete prefix **before EOF**, then sends
  another fragment spanning complete groups and tricky endings. This
  exercises carry counts 0 through 3 without assuming pipe write sizes
  equal read sizes.

The D16 freeze is 1,088 successes and 4,136 errors, including all six
diagnostic classes. Do not run alongside timing measurements.

# Single-owner loopback probes (Linux)

These **copies** migrate the original Yavo fixtures. The D5, D19 and D20
Python wire/ownership oracles and the D20 close wrapper are used directly,
not rewritten to match new results. Keep the historical sources and
receipts on their original compiler versions. In particular, D5's
`check.py --example` cleanup fixture substitutes a specific old integer
close call, and D8's historical comparison pins its old source hashes;
neither is an assertion about the new example's spelling.

* `d5.yv` and `d19.yv` own a listener only between the test driver's
  listen and close commands. The D5 oracle exercises GET-only service and
  the D19 oracle exercises bounded GET/POST. No listener sentinel is needed.
* `d5_roundtrip.yv` still covers the original loopback exchanges, preflight
  failures, message limits and invalid responses. The old raw-token probe
  expected a second close to fail. For owners, first check a fresh operation
  on the spent owner returns `Closed`, then require repeated close to succeed.
* `d5_listener.yv` saves the primary result before explicit cleanup. It tests
  260 successes and 260 timeouts, and rejects use after close on both paths.
  `check_cleanup.py` reuses the D5 exact diagnostic and span checker against
  a temporary copy of the real D26 caller.
* `d20.yv` retains the live-child barriers, move, Drop, close, validation,
  repeated response, timeout, GET-only rejection and early EOF cases.
  The [original oracle](../../yv-d20-http/verify/check.py) compares
  **the same FD number and a different socket inode**, not just FD counts.
  In each 285-trial run, it requires 40 listener and 160 connection reuses;
  the stale owner must not affect the replacement. The audit expects
  729 native socket closes. In the injected run, the wrapper reports EIO
  *after* each real socket close: a successful primary operation then
  reports the cleanup error, but any prior primary error wins. This does
  not model a kernel retaining a descriptor after a failed close.

Run from the checkout root, with an absolute path to the D26 compiler,
its locked local toolchain, and a private output directory with spare
bytes and inodes above the protection floor. No remote endpoints; the
fixtures bind only 127.0.0.1 on ephemeral ports. Do not use Python -O.
Skip any builds already available for this exact compiler and source.

```sh
set -eu
d=experiments/yv-d26-http/runtime
v=experiments/yv-d20-http/verify
python3 -B "$d/check_cleanup.py" "$YAVO"
for name in d5 d19 d20 d5_roundtrip d5_listener; do
    "$YAVO" build "$d/$name.yv" --release -o "$OUT/$name"
done
timeout 30 "$OUT/d5_roundtrip"
timeout 30 "$OUT/d5_listener"
python3 -B experiments/yv-d5-http-verify/check.py "$OUT/d5"
python3 -B experiments/yv-d19-http/verify/check.py "$OUT/d19"
"$YAVO" emit-c "$d/d20.yv" -o "$OUT/d20.c"
cc -std=gnu11 -O1 -g -fno-strict-aliasing -DYV_ALLOC_CHECK -Icompiler/runtime \
    "$OUT/d20.c" "$v/close_audit.c" -Wl,--wrap=close -pthread -lm -o "$OUT/d20-audit"
python3 -B "$v/check.py" "$OUT/d20" --audit "$OUT/d20-audit"
```

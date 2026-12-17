# D25 Base64: stale pipe observation at the last byte

The first run **failed** in the historical harness, before it checked the
decoder's output. [Trace](first-failure.txt) replaces only the private
checkout prefix with `$D25`; original log SHA256
`a4503bc4f6549eb67bf1f44f5e26bf99db9774976ff372c3241a5861a29dbf64`.
The separate D25 rerun passed 792/792. Neither original fixture was edited.

In [fragment](../../yv-d14-stream/verify/streams.py#L61), the writer
samples FIONREAD and only then polls the child. A queued final byte can
be read **between** those operations. When the child rejects that byte
and exits 3, the fixture reports the *old* count of 1 as “producer
blocked”. This path does not require a ten-second timeout. The log does
not distinguish the two [early-error cases](../../yv-d16-base64/verify/check.py#L180)
that end in `!`: `Zm9vZg=!` (byte 7 invalid-padding) and `Zm9vZg==!`
(byte 8 trailing-data). It lacks a second count, stdout and stderr; we
can reproduce the failure signature, not prove which case ran first.

[Linux replay](replay.json): the archived D24 and D25 Release binaries
compare byte-for-byte equal. For each binary the four original early
errors passed normally. With the consumer stopped before the last write
and resumed at the fixture's poll boundary, **all eight** forced runs
raised the stale-count exception in the unchanged helper. Four reproduced
the exact `('producer blocked', b'!', 1, 3)` signature. In all 16 runs
the writer stayed open; the post-exit unread count was zero, and stdout,
error offset, message and status matched. Negative control: closing a
reader with one genuinely unread byte left FIONREAD at 1 on this kernel.

Use the archived Linux Release binaries, or build the same
`examples/base64/main.yv` with the D24 and D25 embedded compilers:

```sh
python3 -B experiments/yv-d26-http/base64/replay.py "$D24_BASE64" "$D25_BASE64"
```

Only the scheduled path expects a specific exception. Unscheduled failures
propagate. The script controls only its own short-lived decoder children;
no mocked ioctl, substituted output or production changes. A future
fixture revision should re-sample the count after exit, still fail for
unread bytes, and always validate status, stdout and stderr.

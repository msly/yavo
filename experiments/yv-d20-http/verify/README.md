# Single-request HTTP owners (Linux, local fixture only)

Run from the repository root with the D20 compiler and an existing private
output directory. This reuses D5's control pipe and deadlines; no addresses
or ports are taken from the command line. The Python parent only connects to
the Yavo child's fresh 127.0.0.1 listener.

```sh
v=experiments/yv-d20-http/verify
"$YAVO" build "$v/probe.yv" --release -o "$OUT/owned-probe"
"$YAVO" emit-c "$v/probe.yv" -o "$OUT/owned-probe.c"
cc -std=gnu11 -O1 -g -fno-strict-aliasing -DYV_ALLOC_CHECK -I compiler/runtime \
  "$OUT/owned-probe.c" "$v/close_audit.c" -Wl,--wrap=close -pthread -lm -o "$OUT/owned-probe-audit"
python3 -B "$v/check.py" "$OUT/owned-probe" --audit "$OUT/owned-probe-audit"
```

Without `--audit`, the same checks run on just the supplied binary (e.g.
a sanitizer build). Each pass runs 285 trials in one process. Parent and
child pause at ownership transitions, including after explicit close but
before scope exit. Each trial must return to the initial FD count *while
the child is still alive*. A reused FD must have the same number but a new
socket inode; the old owner must not affect the replacement.

- `listener`: move, close, reuse, close again, reject old port lookup.
- `close/ok/reject/deadline`: move a POST connection, then explicitly close,
  respond, reject unsupported status, or reject invalid timeout. Reuse its
  FD for GET. Closing again succeeds and re-answering gets Closed. The new
  request must receive only its own response.
- `abandon/error`: return without responding, with and without a primary
  application error; the peer observes EOF.
- `get/get-only/eof/accept-timeout/read-timeout`: normal GET, POST rejected
  by GET-only API, partial body with EOF, no client, incomplete body without
  EOF. Check status, wire bytes, error code, byte offset and OS code.

The optional linker wrapper counts successful native IPv4 stream socket
closes and flags failed native closes. One run also reports EIO **after**
each real successful socket close. Explicit close and otherwise-successful
respond must then report Io/EIO. A prior validation, timeout, EOF or
application error must win instead. This checks the number of OS closes
(729 per audited run), not the number of high-level calls. It does not
simulate a kernel retaining a descriptor or prove arbitrary concurrency.

# D26: one typed HTTP API

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

This batch starts after D25 (`dfef68b`). Only loopback HTTP/1.1 is
supported: one request per TCP connection, no new protocol features.
The client still takes a numeric port: `get(port, target, timeoutMs)`,
`post(port, target, body, timeoutMs)`. A port number is not a socket token.

| Experimental D25 call | D26 call |
| --- | --- |
| `listenOwned()` or raw `listen()` | `listen() → HttpListener` |
| `listenerPort(listener)` or raw `port(token)` | `port(listener) → int` |
| `acceptGetOwned(listener, ms)` or raw `accept(token, ms)` | `accept(listener, ms) → HttpConnection`, GET-only |
| `acceptOwned(listener, limit, ms)` or raw `acceptRequest(token, limit, ms)` | `acceptRequest(listener, limit, ms) → HttpConnection`, GET or bounded POST |
| `respondOwned(&conn, status, body, ms)` or raw `respond(token, …)` | `respond(&conn, status, body, ms)` |
| raw `close(token)` | `closeListener(&listener)` or `closeConnection(&conn)` |
| `.state`, raw request `.socket`, `HttpRequest` / `HttpIncoming` | No replacement for raw tokens or implementation state; use `HttpConnection.target/method/body` for request data |

Each owner stores its private token directly and has its own Drop.
Queries and accepts borrow the listener. Respond disarms the connection
before checking the response or performing I/O, so a second response
returns Closed even after a failed first attempt. Explicit close is
idempotent, and Drop is best effort. A cleanup error is reported by
explicit close, but never replaces a prior parse, validation, timeout,
transport or application error. The TCP primitives remain available as
a separate low-level API: HTTP field privacy is not process isolation
or a prohibition on other code opening TCP sockets.

The Linux probes in [runtime](runtime/README.md) use 127.0.0.1 with
ephemeral ports. New probes migrate the old fixture logic, so the
historical source and receipts remain unchanged. The old `.state`
observations were not a released stable contract; the compile-only
suite compares them to the new rejection and tests new private fields.
No SSH, service discovery, external network or hosted CI is needed.

## Reproduction

Use Bash with the locked local Zig toolchain, GCC, Python and Linux
procfs. Keep at least 3 GB and 150,000 free inodes **after** the expected
growth, including the seed build. Put TMPDIR and both Zig caches under
a private scratch directory with that budget. Run at repository root.

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$OUT/seed"
YAVO="$OUT/seed/yavo"
for app in loopback-json url-query-loopback rest-json-loopback; do
  "$YAVO" build "examples/$app/main.yv" --release -o "$OUT/$app"
  python3 -B "examples/$app/check.py" "$OUT/$app"
done
mkdir "$OUT/boxes"
python3 -B experiments/yv-d26-http/alloc/compare.py "$D25" "$YAVO" --out "$OUT/boxes"
```

`D25` is the compiler built at the baseline, not a release binary.
The last probe counts real allocator entries from C emitted by the two
embedded compilers; it instruments a private header copy only, keeps
the runtime live-allocation guard enabled, and validates the exact same
wire bytes on both sides. It measures Box allocations, not all heap
traffic or HTTP latency.

[Base64](base64/) contains a separate D25 fixture investigation,
not a change to Base64 or historical test code.

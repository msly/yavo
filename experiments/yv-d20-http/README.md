# YV-D20: HTTP socket ownership

The legacy integer API is unchanged. New code can opt in to two distinct,
move-only owner types in `std/http`. No new network or wire capability
is introduced.

| Ownership operation | API |
|---|---|
| Create a listener bound to an OS-assigned port on 127.0.0.1 | `listenOwned() -> HttpListener ! HttpError` |
| Query a port through a read-only borrow | `listenerPort(listener)` |
| Accept one bounded GET/POST, or use the original GET-only grammar | `acceptOwned(listener, maxBody, timeoutMs)` / `acceptGetOwned(listener, timeoutMs)` |
| Send a single response and relinquish the accepted socket | `respondOwned(&conn, status, body, timeoutMs)` |
| Close early, optionally observe a close error | `closeConnection(&conn)` / `closeListener(&listener)` |

An `HttpConnection` exposes the target, method and body. It is not usable
as a listener. The listener is borrowed, not moved, by accept/port and
can be shared through a scoped read-only borrow. The connection and
listener themselves can be moved, not copied. Normal scope exit, early
return and propagated errors drop live owners. Explicit close and
respond disarm the owner before releasing the socket. Repeated explicit
close is a no-op; a later respond returns `Closed`. Drop is best effort;
it never replaces an application error. If response validation or sending
fails, close is still attempted and the primary error wins. If accept
fails during parsing or times out after socket creation, the existing
transport releases the socket before it could become an owner.

## What is and is not sealed

Yavo does not currently make struct fields private. We tested a plain
private nested record and an enum and did not use either. The public
wrappers contain a **private interface** Box. The concrete Drop state
and raw native tokens are not in the projected public types. The
private interface's projected methods also expose only safe operations:
a port number (not a token), a typed accepted connection, response and
close. No raw-token adoption or export. Callers may still move or swap
two existing boxes of the same kind and may edit the public request
metadata. The metadata is not a tamper-resistant routing credential.
The old int API remains intentionally explicit and is not isolated or
made safe by this addition. Runtime generation checks remain the final
defense against stale legacy tokens and OS descriptor reuse. Abrupt
process termination is not a promise of language Drop execution.

Each successful typed listener or accepted connection allocates one
box, with dynamic dispatch on its small set of operations. There is no
claim of a zero-overhead abstraction. Both migrated real examples retain
their existing CLI behavior and run the same frozen CLI acceptance
scripts. The paired timing driver measures complete invocations against
the D19 binaries, with a warmup and twelve alternating blocks of eight
identical runs per arm. It verifies output bytes, records process RSS and
CPU, and includes startup, threads and loopback I/O, not just Box cost.

## Reproduce offline on Linux

Use locked Zig 0.17.1 and one build output in a checked private scratch
mount. Keep 3 GB and 150,000 inodes available **after** expected growth,
and set `TMPDIR` and Zig caches to that scratch area. Full is not part of
this targeted run.

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$SCRATCH/seed"
YAVO="$SCRATCH/seed/yavo"
python3 -B experiments/yv-d20-http/negative/check.py "$YAVO"
"$YAVO" build experiments/yv-d20-http/verify/probe.yv --release -o "$SCRATCH/owned-probe"
python3 -B experiments/yv-d20-http/verify/check.py "$SCRATCH/owned-probe"
```

See the fixture READMEs for the additional close audit and sanitizer
commands. To verify the migrated examples, build
`examples/loopback-json/main.yv` and `examples/rest-json-loopback/main.yv`
and pass each binary to its sibling `check.py`. Use the old and new
Release binaries as arguments to `perf/paired.py` in the order
`old-get new-get old-rest new-rest`.

For the primary timing series, compile the existing Linux child meter once:
`cc -O2 -std=c17 tools/ci/perf_wait4.c -o "$SCRATCH/meter"`. Supply
`--meter "$SCRATCH/meter" --scratch "$SCRATCH"`. This smaller C launcher
records the child high-water RSS without inheriting the Python launcher's
larger pre-exec high-water figure. Preserve the timer's scratch files
separately from the benchmark JSON.

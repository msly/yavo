# Bounded TCP round trip (experimental std/net)

This ordinary Yavo test starts its own IPv4 and IPv6 loopback listeners on
ephemeral ports. Nothing contacts a remote system. It sends binary data, shuts
down the **write half**, receives the reply, then observes EOF. No DNS, TLS,
scope IDs or packet protocols. Sending a zero-length vector is *not* a FIN.

```sh
# Absolute path to the candidate compiler and its configured locked Zig.
(cd examples/net-loopback && "$YAVO" test --json)
python3 -B examples/net-loopback/check_diagnostics.py "$YAVO"
```

An explicit numeric endpoint is required; only bind accepts port 0. Unspecified
addresses are not connect destinations. IPv6 listeners use IPV6_V6ONLY. A
read returns 1..limit bytes when data is available and zero on EOF; a successful
write means the entire supplied slice was sent. On a write error a prefix may
already have been sent, so do not blindly retry the whole message. Deadlines are
per operation, 1..2,147,483,647 ms; the read limit is 1..65,536 bytes. The two
typed owners Drop once, including on a propagated error; explicit close reports
cleanup errors and repeated owner close is a no-op. Repeating shutdownWrite is
not a portable substitute for closing: rely on it only for the first send FIN.

The types prevent forged tokens and listener/stream mixups **through this
API**. The legacy low-level std/tcp integer-token capability still exists.
There is no claim of process isolation from code that also uses that capability.
Named owners wrap a private token and derive Send/Sync structurally. The test passes an owned stream to one scoped worker and a borrowed stream to another; it does not require concurrently writing frames to be atomic.
There is no split-ownership contract or kernel-to-user zero-copy guarantee. APIs are experimental, not a new stable ABI or release.

## Reuse a receive buffer

`net.readInto(stream, &dst, limit, timeoutMs)` returns the number of bytes
read. It replaces rather than appends: success exposes exactly those bytes,
zero is EOF, and any reported error leaves `dst.len() == 0`. Old bytes are not
securely erased. It retains caller-owned storage on all normal returns. Reserve
the largest intended limit once; later calls up to that capacity do not grow
the vector. Otherwise, growth after readability may round capacity up, never
past 65,536 bytes for storage grown by this operation. A larger pre-existing
allocation is neither shrunk nor replaced. The OS reads directly into the
destination; no intermediate user-space byte vector is copied. This is
**not** a throughput or kernel zero-copy claim. As for
`net.read`, both bounds are checked before the token, then the original single
deadline covers waiting and retries. Only this new API empties the caller's
destination; the old allocating API and write's partial-failure contract remain.

```yavo
var chunk: Vec[byte] = []
chunk.reserve(4096)
loop {
    let n = try net.readInto(stream, &chunk, 4096, 1000)
    if n == 0 { break }
    // Consume chunk (or a borrowed slice) before the next read.
}
```

`buffer_test.yv` uses the same live stream for one scoped reader and one writer
at each endpoint, on both loopback families. The two directions carry different
binary data; a FIN stops only its sending direction. Different readers must
have independent buffers. No new task runtime or multi-writer frame contract.

Optional Linux allocation/backpressure check, with a fresh output path:
```sh
cc -std=c17 -O2 -fno-strict-aliasing -DYV_ALLOC_CHECK -pthread \
  examples/net-loopback/audit_read_into.c -Wl,--wrap=realloc,--wrap=send,--wrap=recv \
  -lm -o "$OUT/net-read-audit"
(ulimit -n 24; "$OUT/net-read-audit")
```
The scoped realloc counters exclude setup and optional reservation. The
short-write control caps individual sends; the stalled-peer test separately
uses real kernel buffer limits. It compares bytes accepted by send with bytes
actually received after half-close, not an assumed TCP segmentation.

## Connected stream endpoints

`net.localEndpoint(stream)` and `net.peerEndpoint(stream)` borrow an open
stream and return an independent `Endpoint` with numeric address text and the
actual port in host order. They read the OS socket, not the requested destination
or a cached listener address. No DNS or new socket is opened; the owned text may
allocate. IPv6 scope identifiers are not representable and therefore rejected
as `.InvalidArgument`; an OS query/formatting error is `.Io(code)`; an explicitly
closed owner yields `.Closed`. Write-half shutdown does not close the stream.
The snapshots can outlive the stream and do not confer connection ownership.

`endpoint_test.yv` compares both ends of real IPv4/IPv6 loopback connections,
including a half-close, reply, explicit close and saved endpoint after close.
The Linux test-only runtime witness checks wrong-kind and stale tokens,
injects malformed/native errors, and measures reused output storage and final
FD/live-block counts. No remote contact:

```sh
(cd examples/net-loopback && "$YAVO" test --json endpoint_test.yv)
cc -std=c17 -O2 -fno-strict-aliasing -DYV_ALLOC_CHECK -pthread   examples/net-loopback/audit_endpoint.c -Wl,--wrap=getpeername,--wrap=realloc   -lm -o "$OUT/net-endpoint-audit"
(ulimit -n 24; "$OUT/net-endpoint-audit")
```

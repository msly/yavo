# Serving a bounded number of TCP connections

`std/netserve` is an experimental ordinary Yavo module built on [`std/net`](../net-loopback/README.md), scoped OS threads, a bounded channel of owned streams and a short control mutex. No runtime slot expansion, detached thread, new language operation or per-request callback box. Import it only when needed. `main.yv` runs an IPv4 loopback pair-sum service: send two unsigned bytes, receive their sum as exactly two big-endian bytes, then EOF. A partial request times out or ends at EOF without a reply. It is not a relay or proxy.

1. Create a single-use `Server` using `netserve.create(workers, waiting)`; invalid limits return `tcp.Error.InvalidArgument` before opening any socket. Bind your own listener, e.g. on `127.0.0.1:0`.
2. Implement `StreamHandler.handle(self, stream: net.Stream) -> ServeAction` in your module. The stream is **borrowed**, not a token to close or retain. Return `.Continue` for ordinary success or request-local failure; `.Stop` requests a graceful stop. A synchronous handler can use the same clock across all its reads/writes for a whole-request deadline. The example does this and counts short requests, timeouts and I/O errors separately.
3. Call `netserve.serve(server, listener, handler, pollMs)`. It shares the handler by scoped reference: the concrete type has to be `Sync`. Dispatch is monomorphized. A handler using `Rc` is rejected at the shared spawn argument; today's compiler reports the primary inside the embedded module, not at the caller. For a dereferenced generic argument, an explicit `serve[MyHandler](...)` is a valid spelling. No change to generic inference or the CLI.
4. Another thread can call `netserve.stop(server)`. It is idempotent. Closing the queue wakes a blocked sender and receivers. Workers finish every item **admitted to the queue**; a sender that loses the race to close drops its unqueued stream. This is not forced cancellation: while idle the accept loop polls every `pollMs` (1..1000); active handlers must return. An accept error other than timeout is preserved after drain/join. The caller still owns the listener. Stopping before first serve makes that run a no-op; a second or overlapping serve on the same Server is rejected. An invalid poll interval does not consume a run.

## Limits and failure boundaries

Up to 32 workers and 128 pending streams per server. With W workers and Q queue entries the application can hold **W + Q + 1 accepted streams**: include the producer blocked handing off its last accept. Count the listener separately. A full queue blocks the producer; it does not keep accepting or allocate more threads. Pending connections in the kernel backlog, client sockets, other services, FD limits, thread stacks and the process-wide 256-slot TCP table are **not** reservations under this bound. Bytes held by handlers must be bounded by the application; the pair-sum example requests two bytes. Its deadline starts at handler entry, not in the kernel backlog or while queued. A call to stop neither closes another thread's listener nor interrupts arbitrary OS operations, panic or OOM. For timely draining, bound handlers and size the queue accordingly. No high-density or cross-platform throughput claim.

The example takes four integers: workers, waiting slots, per-request milliseconds and the number of finished attempts at which to request stop. The last number is **not** a hard request cap: other admitted requests still drain. Logs are totals, not per-connection output. No network configuration or remote peers are required.

## Replay

Run from the repository root with the candidate compiler and its configured locked Zig. Use a fresh output directory.

```sh
(cd examples/net-service && "$YAVO" test --json)
"$YAVO" build examples/net-service/main.yv --release -o "$OUT/pair-sum"
python3 -B examples/net-service/check.py "$OUT/pair-sum" --diagnostics "$YAVO"
python3 -B examples/net-service/check.py "$OUT/pair-sum" --timing
```

The independent Linux client drives real loopback sockets, checks every reply, observes child socket FDs/thread counts via /proc, and forces an actual accept failure with RLIMIT_NOFILE=24. It distinguishes in-handler, queued, waiting-to-send and kernel backlog connections. The native Yavo test also exercises an externally requested stop, repeated start/stop, a borrowed listener and a closed listener. Default discovery does not execute `reject_*.yv`; the `--diagnostics` command checks the three negatives and their original primary locations in text mode.

The optional measurement interleaves 1 and 4 workers for eight pairs with the same queue (4), client concurrency (8), nonce-free byte sequence and independent response hash. Each run warms up 16 requests before timing; setup, builds, startup, teardown and hashing are outside the window. Timings include the local Python clients, connect, request, response and close. Per-run raw elapsed time, median/MAD, paired percent changes, observed handler concurrency and server peak RSS (Linux VmHWM, not allocated bytes) are printed as JSON lines. The two-worker-count comparison is not an event-loop comparison or a claim that parallelism always wins. Lock contention and kernel memory are not measured.

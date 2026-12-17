# D5: loopback TCP

`use std/tcp` provides blocking calls on **IPv4 127.0.0.1 only**. There is no
hostname, address selector, DNS lookup, proxy, TLS, or external bind. Every
listener gets a fresh OS-assigned port. Reachability by another local process
is still possible: do not treat the interface as authentication.

```text
listen()                                  -> int ! tcp.Error
port(listener: int)                       -> int ! tcp.Error
accept(listener: int, timeoutMs: int)     -> int ! tcp.Error
connect(port: int, timeoutMs: int)         -> int ! tcp.Error
read(socket: int, limit: int, timeoutMs: int) -> Vec[byte] ! tcp.Error
write(socket: int, data: []byte, timeoutMs: int) -> () ! tcp.Error
close(token: int)                         -> () ! tcp.Error
nowMs()                                   -> int
```

- Each listen, accept and connect success transfers one token. Close each
  exactly once, including all failure paths (see [probe.yv](probe.yv)).
  Closing a listener does not close sockets it already accepted. An `int`
  token is not a file descriptor, not an unforgeable capability and not
  RAII: copies share the same resource. At most 256 live tokens per process;
  exhaustion reports `.Io(EMFILE)` or the Winsock equivalent. The generation
  never wraps. Stale, unknown and already-closed tokens return `.Closed`.
- `.InvalidArgument`: wrong kind of live token, port outside 1..65535,
  read limit outside 1..65536 or timeout outside 1..2147483647 ms.
  `.Io(code)` preserves a native OS error. `.Timeout` is distinct from EOF.
  Successful reads own 1..limit bytes or an empty vector for orderly EOF.
  A write borrows bytes and completes all of them on success. Failure may
  follow a partial write: close, do not blindly resend the prefix.
- `nowMs()` is monotonic with an unspecified epoch. Each timed call uses a
  single budget across interrupts and partial progress. For multiple calls,
  pass the remaining time from an overall deadline; stop if it is not positive.
  These are socket wait budgets, not scheduler or real-time guarantees.
- Concurrent close invalidates the token, waits for active operations to
  release their pins, then closes the descriptor once. Pending operations
  check for cancellation in at most 20 ms polling slices. An operation
  already in progress may succeed. Serialize competing writes/reads in the
  application when message order matters. There is no frame synchronization.

## Local checks

Linux; use a D5 compiler for `YAVO`. The audit uses /proc, unmodified default
Linux listen-queue behavior (tcp_abort_on_overflow=0) and requires at least
256 spare file descriptors plus room for test bookkeeping. No pre-existing
service or fixed port is used.

```sh
set -eu
t=experiments/yv-d5-tcp
d=$(mktemp -d "${TMPDIR:-/tmp}/yv-tcp.XXXXXXXX")
"$YAVO" emit-c "$t/probe.yv" -o "$d/probe.c"
for src in "$t/audit.c" "$d/probe.c"; do
    for opts in '-O0' '-O2' '-O1 -g -no-pie -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all'; do
        gcc -std=c17 $opts -Icompiler/runtime -DYV_ALLOC_CHECK -pthread "$src" -lm -o "$d/test"
        ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 timeout 20 "$d/test"
    done
done
for target in x86_64-windows-gnu aarch64-macos; do
    "$ZIG" cc -target "$target" -std=c17 -Werror -c "$d/probe.c" -Icompiler/runtime -o "$d/$target.o"
done
```

Observed on Linux in each of the three GCC builds (initial descriptor count
can vary; the ending count must match):

```text
peers=256 cap=256 fd=3->3 yv=0 deadlines=4 eintr=ok blocked_close=3 stale=ok sigpipe=ok
loopback=ok binary=ok timeout=ok eof=ok stale=ok
```

The audit interrupts a pending accept, fills its own backlog to exercise
connect timeout, stalls reads and writes, checks partial output, cancels
blocked accept/read/write calls, resets a peer with default SIGPIPE behavior,
forces descriptor reuse and tests capacity/generation exhaustion. Four workers
each round-trip 64 locally created socket pairs. Descriptor counts, slot pins
and Yavo allocation counters must balance. LeakSanitizer was blocked by the
traced environment; ASan/UBSan above is not a LeakSanitizer result. Both Zig
0.17.1 cross-target **object** builds succeeded; no Windows/macOS native
execution or cross-link is asserted here.

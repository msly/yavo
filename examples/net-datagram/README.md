# Bounded datagrams (experimental std/net)

Use the same numeric `Endpoint` and `tcp.Error` as streams. Explicit
`bindDatagram` takes an IPv4/IPv6 literal and a port (0 to ask the OS);
`datagramPort` returns the actual bound port. There is no default wildcard
bind, name lookup or scope-ID syntax. A bound IPv6 socket is IPv6-only.
The example only binds loopback and exits after four messages.

`sendTo` sends one 0..65507-byte message to a numeric destination in the
same family (nonzero port and non-wildcard address). Zero is a real datagram.
Success means local acceptance, not remote delivery, order or exactly-once
transport. The 65507-byte bound is argument validation, not a guarantee that
the operating system accepts every such size. A smaller native packet-size
limit is reported as the original `Io(code)`, never as a successful partial
datagram or as a hidden fragmentation/retry. The receiver never concatenates
messages. In
`receiveFrom(s, &dst, limit, timeoutMs)`, 0..65535 is the maximum accepted
payload length. Match the result:

* `.Received(peer)`: `dst` holds the exact bytes; `dst.len()` can be zero.
  The source address is the numeric form reported by the OS. A scoped IPv6
  source cannot be represented by Endpoint; that message is consumed and
  returns InvalidArgument without payload.
* `.Truncated`: one larger datagram has been consumed and discarded; no
  partial bytes or source are published. The next call starts a new message.
* Failure: `dst` is empty, not securely erased. Invalid bounds precede a
  closed handle. Timeout is 1..2147483647 ms for one operation, including
  retries, and is not a zero-length message or EOF.

A successful receive may allocate a small owned numeric address String.
The reusable payload Vec grows only after readiness, to at most 65536 bytes
for storage allocated by this operation; reserve `limit + 1` to accommodate
the private truncation probe without growing it on later calls. Existing
larger capacity is not shrunk. Call-scoped borrows never expose descriptors.
The non-Copy socket can move; scoped workers can use shared borrows with
separate receive buffers. Which reader gets which message is unspecified.
`closeDatagram(&s)` is exclusive and idempotent; Drop releases automatically.
Use-after-move, cloning an owned socket, and closing during a live shared
borrow are rejected. Legacy integer TCP operations cannot close or read UDP
owners. The existing process-wide table is still 256 live sockets in total,
not 256 per transport. No DNS, multicast membership, fragmentation control,
connected UDP, reliable delivery or nonblocking user API is implied.

```sh
(cd examples/net-datagram && "$YAVO" test --json)
"$YAVO" build examples/net-datagram/main.yv --release -o "$OUT/echo"
python3 -B examples/net-datagram/check.py "$OUT/echo"
python3 -B examples/net-datagram/check_diagnostics.py "$YAVO"
cc -std=c17 -fno-strict-aliasing -O2 -DYV_ALLOC_CHECK -pthread examples/net-datagram/audit.c -lm -o "$OUT/audit"
(ulimit -n 24; "$OUT/audit" low)
(ulimit -n 512; "$OUT/audit" table)
```

The native seed network gate measures Darwin's actual independent loopback
UDP size capability first. The unchanged default full-size success assertion
is required on Linux/Windows; the test-only alternate is selected on Darwin
only after native 65507-byte `EMSGSIZE` (40), no delivered datagram and a
matching 8192-byte recovery are observed, then the Yavo operation must return
that exact error and pass the remaining assertions. No OS settings change.

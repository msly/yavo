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
There is no split-ownership contract for concurrent use or zero-copy receive
in this slice. APIs are experimental, not a new stable ABI or release.

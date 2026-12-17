# Experimental loopback HTTP

The public `std/http` module is written in Yavo. It uses `std/tcp` for
IPv4 loopback sockets and `std/httpframe` for head validation. It is for
local services, **not** an Internet client, TLS stack or production server.
There is no host or bind-address argument. Use self-created ephemeral
ports only; a loopback port does not authenticate its peer.

```text
http.listen()                                        -> int          ! HttpError
http.port(listener: int)                             -> int          ! HttpError
http.accept(listener: int, timeoutMs: int)            -> HttpRequest  ! HttpError
http.respond(socket: int, status: int, body: str,
             timeoutMs: int)                         -> ()           ! HttpError
http.close(handle: int)                              -> ()           ! HttpError
http.get(port: int, target: str, timeoutMs: int)      -> HttpResponse ! HttpError
```

1. `listen` binds `127.0.0.1:0`; `port` reads the OS-selected port.
   Treat integer handles as opaque tokens, not file descriptors or ports.
2. `accept` waits for one connection and one valid GET. Errors close any
   accepted socket. On success use `request.target` (owned, original
   spelling preserved) and either `respond(request.socket, ...)` **once**
   or `close(request.socket)` if abandoning the request. Even an invalid
   status, oversized body or expired send budget consumes this socket.
   Keep the listener for more requests; `close(listener)` on every exit.
3. `get` connects only to `127.0.0.1:port`, writes a GET with a numeric
   Host including the port and `Connection: close`, reads one response,
   and always closes its connection. `response.status` includes 4xx and
   5xx as ordinary HTTP results. `response.body` is an owned UTF-8 String.
   No redirect following, proxy/environment routing or DNS.
4. Timeouts are **1..2147483647 ms per call**, not per read. Connect,
   write and reads in `get` share one monotonic deadline; accept and reads
   in `accept` share another. Send a response under its own budget.
   Do not retry a partial write. The first operation error takes precedence
   over a simultaneous close error.

See [the Yavo probe](probe.yv) for scoped concurrent client and server
calls. Its assertions and panics are test failures, not caller error
policy. For a complete application see
[loopback-json](../../examples/loopback-json/main.yv).

## Wire contract

- One HTTP/1.1 GET per connection. Target is an ASCII origin-form path
  starting with `/` and optional query. Percent escapes must be complete;
  no decoding, normalization, URL, fragment, control characters or spaces.
  No caller-supplied headers. Requests need one loopback Host and no
  body (Content-Length absent or zero).
- At most **8192 bytes including CRLFCRLF**, at most 64 header fields.
  A response requires a single Content-Length of **0..1048576 bytes**.
  Incoming statuses 200..599 excluding 204, 205 and 304. No informational
  response, upgrade, Expect, trailers, transfer/content coding, keep-alive,
  pipelining or implicit EOF framing. See `std/httpframe.yv` for the full
  head grammar and typed rejection sites.
- The service sends 200, 400, 404 or 500 with a fixed reason phrase,
  exact byte count, `Connection: close` and `Content-Type: application/json`.
  Callers supply already encoded JSON; HTTP does **not** validate its syntax.
- Reject surplus bytes already returned by a read. Never wait for peer
  EOF after a complete frame: unread/later bytes are not inspected and cannot
  become another request on this connection. No truncated success.
- `HttpError.code` is a String (`Timeout`, `Closed`, `InvalidArgument`, `Io`,
  `UnexpectedEof`, `ExtraData`, `InvalidUtf8`, or a framing/validation
  error such as `DuplicateLength`, `HeadTooLarge`, `BodyTooLarge`).
  `offset` is the zero-based wire offset for received data errors,
  including EOF at bytes received. `osCode` carries the OS number for
  `Io`; unused numeric fields default to zero.

## Reproduce on Linux

Use a compiler built with these std modules and runtime. From the checkout:

```sh
set -eu
D=experiments/yv-d5-http
B=$(mktemp -d)
C=$(command -v yavo)
"$C" check "$D/probe.yv"
python3 "$D/reject.py" "$C"
"$C" build "$D/probe.yv" -o "$B/debug"
"$C" build "$D/probe.yv" --release -o "$B/release"
"$C" emit-c "$D/probe.yv" -o "$B/probe.c"
cc -std=gnu11 -Werror=return-type -O2 -DYV_ALLOC_CHECK -Icompiler/runtime "$B/probe.c" -pthread -lm -o "$B/alloc"
cc -std=gnu11 -Werror=return-type -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined \
   -fno-sanitize-recover=all -no-pie -Icompiler/runtime "$B/probe.c" -pthread -lm -o "$B/san"
for bin in debug release alloc san; do
    ASAN_OPTIONS=detect_leaks=0:abort_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
        timeout 30 "$B/$bin"
done
```

Expect six compile rejections, then `http ok` from each executable. The
probe uses a single listener, six successful exchanges, nine preflight
rejections before connecting, an empty accept timeout, three rejected
responses and an abandoned request. It checks exact and one-over head
and body bounds, UTF-8 byte counts, error statuses, EOF before any bytes
on local response rejection, and stale token errors. The allocation-count
check is separate from ASan/UBSan; enable LeakSanitizer on hosts supporting
thread attachment. Independent wire peers live in
[`yv-d5-http-verify`](../yv-d5-http-verify/).

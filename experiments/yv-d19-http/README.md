# YV-D19: bounded loopback POST

This is single-message HTTP/1.1 over the existing loopback transport.
The legacy GET client and GET-only acceptor are unchanged. Opt in to
request bodies by using these new APIs:

- `http.post(port, target, body, timeoutMs) -> HttpResponse ! HttpError`
  sends caller-encoded JSON, a decimal byte `Content-Length`, and
  `Connection: close`. The port is local loopback, not a URL. The request
  limit is 1,048,576 bytes. The caller inspects `status` (including valid
  4xx/5xx replies); the library does not parse JSON for the caller.
- `http.acceptRequest(listener, maxBody, timeoutMs) -> HttpIncoming ! HttpError`
  accepts GET or POST. The success value contains the owned UTF-8 body,
  raw target, method name, and a socket handle to `respond` or `close`.
  Accept/parse failures close the accepted socket, not the listener.
  `maxBody` is explicit in 0..1,048,576. A POST needs one Content-Length
  even when it is zero; a GET body is still forbidden.
- `httpframe.parseRequestHead(head, maxBody)` is the pure opt-in parser.
  `httpframe.parseHead` keeps the GET/response grammar and type.

Both directions retain the 8 KiB header limit, one absolute deadline per
receive/exchange, and exact decimal byte framing. A split read does not
renew the deadline. Early EOF is an error; surplus bytes already read
are rejected, but the reader does not wait for EOF after a complete
body. No connection reuse. Error offsets are wire byte offsets for
parser, early-EOF and UTF-8 failures. Non-UTF-8 text is not passed to the
caller. Framing failure is a typed error and close, not an automatic
HTTP response. The responder can explicitly return JSON application
errors after it owns a valid request socket. No redirects, TLS, chunked
coding, request retries, new bind addresses, or remote hosts.

The example writes JSON to one key on a scoped Yavo server, then reads
it on a new connection. It decodes the path key and ordered form query
via `std/url`, and parses/renders JSON using `std/json`. Both client and
server are ordinary Yavo; the test-only Python code provides a separate
comparison and sends only to sockets it creates on 127.0.0.1.

## Reproduce offline

Use locally available locked Zig 0.17.1. Put `TMPDIR` and the Zig caches
in a checked private scratch directory, not a near-full temporary
partition. Budget growth **in addition** to the 3 GB / 150,000 inode
floors. From the D19 checkout:

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$SCRATCH/seed"
YAVO="$SCRATCH/seed/yavo"
(cd experiments/yv-d19-http/native && "$YAVO" test --json)
"$YAVO" build examples/rest-json-loopback/main.yv --release -o "$SCRATCH/rest"
python3 -B examples/rest-json-loopback/check.py "$SCRATCH/rest"
"$YAVO" build experiments/yv-d19-http/verify/probe.yv --release -o "$SCRATCH/probe"
python3 -B experiments/yv-d19-http/verify/check.py "$SCRATCH/probe"
```

For GET regressions, compile the unchanged entry points
`examples/loopback-json/main.yv`, `examples/url-query-loopback/main.yv`,
and `experiments/yv-d5-http-verify/probe.yv` with that compiler, and run
each sibling `check.py` against the corresponding executable. This is
targeted qualification, not a claim that Core or Full was rerun.

For the sanitizer run, emit C instead of rebuilding the compiler:

```sh
"$YAVO" emit-c experiments/yv-d19-http/verify/probe.yv -o "$SCRATCH/probe.c"
cc -std=c17 -O1 -g -fno-strict-aliasing -DYV_ALLOC_CHECK -fno-pie -no-pie \
  -fsanitize=address,undefined -fno-omit-frame-pointer -I compiler/runtime \
  "$SCRATCH/probe.c" -pthread -lm -o "$SCRATCH/probe-san"
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  YAVO_ALLOC_CHECK=1 python3 -B experiments/yv-d19-http/verify/check.py "$SCRATCH/probe-san"
```

This does not qualify LeakSanitizer. The live FD check compares each
post-close state to the same still-running process's starting count.

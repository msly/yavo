# URL query over loopback HTTP

Build with the D26 typed HTTP API and `std/url`. Like the `loopback-json`
example, the process starts one scoped server on an OS-selected
`127.0.0.1` port, performs one GET, joins the server and closes its listener
before consuming the JSON response. Each HTTP operation has a 3000 ms
budget. No external host, name resolution or third-party service is used.

The worker borrows an `HttpListener` for the GET-only `http.accept`. It owns
the returned `HttpConnection`; `http.respond` closes it even on error.
The listener is dropped on early return after the scope joins. On success,
`http.closeListener` reports any close error before JSON processing.

```sh
yavo build examples/url-query-loopback/main.yv --release -o url-query-loopback
./url-query-loopback
./url-query-loopback 'a+b c' tag 'a+b c' tag '二&=🚲' '' ''
./url-query-loopback --raw '/echo/a+b?tag=a+b&tag=%2B'
python3 -B examples/url-query-loopback/check.py ./url-query-loopback
```

With no arguments the client constructs this response through a real
request/response round trip:

```json
{"segment":"例/+ ?","pairs":[["tag","a+b c"],["tag","二&=🚲"],["",""]]}
```

Pass a segment followed by zero or more key/value pairs; use `--` before
a segment starting with a dash. The client encodes the segment and
serializes the ordered pairs using `std/url`. The server recognizes
`/echo/<segment>`, splits at the first literal question mark **before**
decoding and returns a JSON array of pairs, not a map. The client parses
the complete JSON and compares it to the JSON of the original unencoded
arguments. Quotes and control characters are escaped by `std/json`.

`--raw TARGET` sends an already serialized origin-form target to that same
private server and prints its validated JSON. In the sample above the
segment is `a+b`, the first tag is `a b`, and the second is `+`. Invalid
UTF-8 such as `/echo/a?k=%FF` reaches the service and returns HTTP 400 with
a zero-based byte offset in the **whole HTTP request target** (`10` here),
not the decoded result, origin header or isolated value. Broken percent
triplets such as `%2G` are rejected by D5's target validator before opening
a listener, as are targets longer than this example's 8000-byte cap.
This is a local demonstration, not an authenticated service.

Exit 0 on success or help; exit 1 for non-200 responses, transport, JSON,
round-trip or output errors; exit 2 on invalid arguments or target.

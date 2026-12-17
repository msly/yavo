# loopback-json

Query one field from a JSON response using the typed `std/http` API.
Each invocation runs both ends of **one** HTTP/1.1 exchange. No external
service, server setup, fixed port, DNS, or TLS is involved.

```sh
yavo check examples/loopback-json/main.yv
yavo build examples/loopback-json/main.yv --release -o loopback-json
./loopback-json              # 你好，"Yavo" 👋
./loopback-json name         # Yavo
./loopback-json features     # ["http","json"]
./loopback-json missing      # stderr: error: field not found (exit 1)
python3 -B examples/loopback-json/check.py ./loopback-json
```

The listener binds to `127.0.0.1` on an OS-assigned port before the server
thread starts. The client uses that port and always requests `GET /v1/info`.
The field name is used **only** for local selection, never interpolated into
a URL or header. The service returns a fixed object with `name`, `message`
and `features`; it uses `json.encodeString` for the quoted Unicode greeting.
This is a local test fixture, not an authenticated server. Do not serve
secrets to other local processes.

`json.selectObject` checks the entire response body (depth limit 8), then
returns the requested top-level value span. Matching is case sensitive.
Strings are decoded using `json.decodeString`; other values retain their
JSON spelling. Output ends with LF. JSON error offsets are zero-based
byte positions in the UTF-8 body. `jsonFailure` takes the starting byte of
the parser input: zero for the whole object or `span.start` for a token.

The example passes 3000 ms to `accept`, `respond` and `get`;
this is not a wall-clock deadline for the entire program. The worker
borrows the listener and owns the accepted connection. `respond`
closes it even on failure. On a failed GET the scope still joins the
server. The listener belongs to `fetch`: if `try exchange(listener)`
returns early, Drop closes it without masking the exchange error. On
success `closeListener` reports any close error before JSON processing.

Exit **0** on success or help (`-h`, `--help`), **1** on a missing field,
HTTP, JSON or output error, **2** on bad arguments (empty field, unknown
option or multiple fields). The Python driver only compares the built CLI's
exit status and output, including a broken pipe on POSIX.

See the [historical D5 Linux verification](verification.md) for the old
integer API baseline. Its compiler and source hashes predate this migration.

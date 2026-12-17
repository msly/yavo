# A two-connection JSON round trip

Build with a compiler containing the D26 typed HTTP API and `std/url`:

```sh
yavo build examples/rest-json-loopback/main.yv --release -o rest-json-loopback
./rest-json-loopback
./rest-json-loopback 'a/b+ c' '雪' 'a+b' 'a b' ''
./rest-json-loopback --raw '/kv?tag=a+b&tag=%2B' '{"key":"k","value":"v"}' k
python3 -B examples/rest-json-loopback/check.py ./rest-json-loopback
```

The three invocations print, respectively:

```json
{"key":"例/+ ?","value":"你好，Yavo!","tags":["a+b c","二&=🚲"]}
{"key":"a/b+ c","value":"雪","tags":["a+b","a b",""]}
{"key":"k","value":"v","tags":["a b","+"]}
```

Each run starts one scoped server on `127.0.0.1:0`. The client sends
`POST /kv?tag=...&tag=...` with a JSON object. The server decodes the key,
value and tags into its own local state and replies `201 {"stored":true}`.
Only then does the client open a fresh connection for `GET /kv/<key>`.
The GET carries neither value nor tags. A different lookup key gets 404.
The one record lasts only until the server exits. There is no DNS, external
host, user-selected port, TLS, chunked transfer or connection reuse. Each
HTTP operation has a 3000 ms timeout.

`fetch` owns the listener and lends it to the scoped worker. The worker
uses `acceptRequest` (bounded GET or POST) for the create step and requires
POST there. It uses `accept` (GET only) for the lookup. Each
`respond`, including an error response, closes its connection. An
early return drops any open owner. The scope joins before listener cleanup;
a server framing error takes priority over the resulting client read error.
`closeListener` reports a close error only after a successful exchange.

Pass `KEY VALUE [TAG...]`, with `--` before a key starting with a dash.
`--raw TARGET BODY READ_KEY` supplies the POST target and body verbatim,
but still encodes the GET key as one path segment. The target must be
origin-form; both targets are capped at 8000 bytes. Only `tag` parameters
are accepted. They retain order, repeats and empty values. A form `+`
means space; a literal plus in a key is part of the key.

The service accepts up to **4096 UTF-8 bytes** of JSON, nesting depth 8.
It requires a nonempty string `key` and a string `value` (possibly empty).
As in `json.selectObject`, the last occurrence of a name wins; unrelated
fields are validated but ignored. Invalid JSON, fields or decoded query
give 400. An oversized declared body is rejected by the HTTP reader:
it closes the connection and the server reports `BodyTooLarge`, not a
synthetic HTTP response.

Exit 0 on success or help, 1 on server/HTTP/JSON or output failure, 2 for
invalid invocation or client-side input checks. Failures go to stderr.

# D5: HTTP/1.1 head parser

`use std/httpframe` provides:

- `validTarget(target: str) -> bool` checks an ASCII origin-form path with
  optional query, at most 8192 bytes. Each percent escape needs two hex
  digits. The path is opaque: no unescaping, normalization or redirects.
- `parseHead(head: str, response: bool, maxBody: int) -> HttpHead ! HttpFrameError`
  accepts exactly one head including the closing empty line, no body.
  Requests return `status=0`, `length=0`, and an owned raw target; responses
  return the status and byte length with an empty target. Errors carry
  `code: String` and `offset: int` (zero-based byte offset, field start for
  field-level errors and input length for premature EOF).

Scope is intentionally narrower than general HTTP:

- At most 8192 bytes including the final CRLFCRLF, 64 fields, body budget
  0..1048576 bytes. Strict CRLF, ASCII token field names, printable ASCII
  or horizontal tabs in values, no folded lines or whitespace before colons.
  Names are ASCII case-insensitive. Unknown well-formed fields are ignored.
- Only `GET` and exactly `HTTP/1.1`. Exactly one Host on requests, none on
  responses. Host is 127.0.0.1 or localhost, optionally followed by a
  decimal port 1..65535 without leading zeros. This is syntax validation,
  not authentication or matching the actual listener port.
- GET has no body; Content-Length may be absent or zero. Responses require
  a single decimal Content-Length, even for zero bytes. Leading zeros are
  decimal, never octal. Duplicate and list lengths are rejected. Only final
  200..599 statuses other than 204, 205, 304 are supported, with a space
  after the three digits and an optional reason phrase.
- No Transfer-Encoding, TE, Content-Encoding, Upgrade, Expect or Trailer.
  Connection is absent or one `close`. No close-delimited responses or
  pipelining. Only the transport handles raw UTF-8 conversion, body reads,
  timeouts, early body EOF and already-buffered surplus data.

Run `python3 experiments/yv-d5-framing/check.py /path/to/yavo --sanitize-cc gcc`
on Linux with the pinned Zig toolchain configured. Add `--local-module` to
use a pre-D5 compiler against the source without the new embedded module.
All parser inputs are generated locally. The probe uses no sockets.

# Native Base64 tests

Use the integrated compiler (absolute path in `YAVO`) with its configured
Zig toolchain. From the checkout root:

```sh
cd examples/base64/native-tests
"$YAVO" test --json
"$YAVO" test -- errors_test.yv
```

Discovery must pass `errors_test.yv`, `quartets_test.yv`, then
`vectors_test.yv`. The second command selects only the first program.
These are ordinary Yavo programs that import `std/base64` and need no
files or input streams at run time.

* `vectors_test.yv` pins all seven [RFC 4648 §10 Base64 vectors](https://www.rfc-editor.org/rfc/rfc4648.html#section-10),
  the §9 binary example and a sample containing NUL and invalid UTF-8.
  Standard and URL-safe alphabets are independent of padding. For the 34
  small cases it enumerates every partition (352 encoder runs and 1,872
  decoder runs), injecting empty chunks and checking both directions
  against constants. A separate stream drains 4,096 complete quanta into
  fresh buffers without keeping an accumulated output.
* `errors_test.yv` tries every single split of 26 malformed inputs (139
  split positions). It checks the first error code, zero-based byte offset,
  exact committed prefix and terminal state. At EOF the offset for a
  missing byte is the input length. For nonzero unused bits the offset
  points to the last data sextet, not the pad that exposed the error.
  Failure or successful finish closes the decoder. Further calls report
  `closed` at the next unread position and must not append any bytes.

* `quartets_test.yv` substitutes every byte in each quartet position,
  under all four modes and across four carry phases. It checks exact
  output and error state. It also splits noncanonical tails around a
  64 KiB chunk boundary and checks preservation of valid output.

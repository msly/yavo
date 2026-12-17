# yavo-base64

Encode a binary file or stream to Base64, or decode it back to **raw bytes**.
Neither direction requires UTF-8. The encoder adds no line breaks, not even
a final newline. Empty input produces empty output.

Use a Yavo build embedding [std/base64](../../std/base64.yv) and
`io.writeBytes`. From the repository root, in Bash:

```bash
set -eo pipefail
out=$(mktemp -d)
yavo check examples/base64/main.yv
yavo build examples/base64/main.yv --release -o "$out/yavo-base64"
b64="$out/yavo-base64"
(cd examples/base64/native-tests && yavo test --json)

# Four bytes: FB FF 00 80 (including NUL and invalid UTF-8).
printf '\373\377\000\200' > "$out/input.bin"
"$b64" encode "$out/input.bin" > "$out/standard"
printf '%s' '+/8AgA==' | cmp - "$out/standard"
"$b64" decode "$out/standard" | cmp - "$out/input.bin"

# URL-safe, unpadded: -_8AgA
"$b64" encode --url-safe --no-padding - < "$out/input.bin" |
  "$b64" decode --url-safe --no-padding - | cmp - "$out/input.bin"
```

## Arguments

```text
usage: yavo-base64 (encode|decode) [--url-safe] [--no-padding] [--] FILE
```

Choose the mode first. Each flag may follow once, in either order. Supply one
regular file or `-` for stdin. Use `--` before a name starting with a dash;
`-- -` reads a file literally named `-`. No arguments are inferred.

* The default alphabet ends in `+/`. `--url-safe` selects `-_` instead; it
  does **not** change padding. There is no alphabet detection or mixing.
* Both alphabets use padding by default: one remaining input byte needs
  `==`, two need `=`, and a full group needs none. `--no-padding` **omits**
  padding on encode and **forbids** it on decode.
* The decoder rejects nonzero unused bits as well as spaces, newlines and
  all other non-alphabet bytes. Use `printf %s`, not `echo`, to supply a
  literal. See [RFC 4648 §§3–5 and §10](https://www.rfc-editor.org/rfc/rfc4648.html)
  for the two alphabets, canonical encoding and test vectors.

## Status and offsets

* **0**: success, including standalone `-h` or `--help` (usage on stdout).
* **1**: `error: read byte N` on open, read or close failure, or
  `error: write` if stdout fails, including help.
* **2**: usage on stderr, before opening the input.
* **3**: `error: byte N CODE` on stderr. N counts original input bytes
  from zero, independent of read boundaries. Missing bytes at EOF use the
  input length. Even at EOF, a noncanonical digit points to its own offset:
  `Zh` with `--no-padding` fails at byte 1.

| CODE | Example | N | Meaning |
| --- | --- | ---: | --- |
| `invalid-byte` | `Zm!v` | 2 | Not a digit of the selected alphabet |
| `invalid-padding` | `Zg=A` | 3 | Expected a second `=`, or found a forbidden `=` |
| `missing-padding` | `Zg=` | 3 | EOF before required padding |
| `invalid-length` | `Z` | 1 | EOF after a single digit in the last group |
| `noncanonical-tail` | `Zh==` | 1 | Last digit has nonzero unused bits (canonical: `Zg==`) |
| `trailing-data` | `Zg==!` | 4 | Any byte after a complete padded group |

A complete valid group is written even if a later byte fails in the **same**
read. For example `Zg==!` writes `f` and exits 3. A failed write of that
prefix takes precedence and may itself be partial. Use a fresh temporary
file and rename only on success if output must be all-or-nothing. Never
redirect onto the input.

## Streaming contract

[std/input](../../docs/input-stream.md) opens a named file once and rejects
non-regular files and a symlink in the last component. The CLI closes the
input at EOF; Drop releases it on early return. Stdin is borrowed, not closed.
Each `input.readBytes` yields at most 65,536 bytes. A short nonempty read is
processed immediately, not treated as EOF.

To reuse the codec, keep one `Encoder{}` or `Decoder{}` across calls. Set
`urlSafe: true` and/or `padded: false` at construction if needed. Pass
`&state, bytes, &out` to `base64.encodeChunk` or `base64.decodeChunk` and
`&state, &out` to `base64.finishEncode` or `base64.finishDecode` at clean EOF.
Both decode calls return `() ! DecodeError`; stop after failure or finish.
All four append to a caller-owned `Vec[byte]`. The [CLI](main.yv) writes it
through `io.writeBytes` and discards it before reading again. Only an
incomplete group crosses reads. The output per chunk is at most 87,384
bytes for encoding or 49,152 for decoding, excluding allocator overhead;
memory does not scale with file length.

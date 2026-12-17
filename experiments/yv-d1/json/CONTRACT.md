# YV-D1: JSON string tokens

The experimental `std/json` module is implemented in Yavo. It handles a
**single string token**, not numbers, objects, arrays, surrounding whitespace
or a complete document. No changes to `String`, `lines` or `split`.

```yv
use std/json

fn main() {
    let value = json.decodeString("\"\\uD83D\\uDE03\"") catch e {
        eprintln("${e.code} at byte ${e.offset}")
        return
    }
    assert(value == "😃")
    println(json.encodeString(value))
}
```

* `json.encodeString(text: str) -> String` returns a quoted, owned token.
  Quote and backslash are escaped. U+0008, U+0009, U+000A, U+000C and
  U+000D use their short escapes; other U+0000..U+001F use lowercase
  `\u00xx`. Other scalar values (including `/`) remain UTF-8, without
  normalization. The result is JSON, **not** HTML- or shell-safe markup.
* `json.decodeString(token: str) -> String ! JsonStringError` takes a
  borrowed UTF-8 string. It accepts the eight short escapes, including
  `\/`, and exactly four hex digits per `\u`. A high surrogate requires
  a second `\u` for its low surrogate. No replacement characters are
  synthesized. The returned string owns its bytes, including embedded NUL.
* `json.decodeStringBytes(bytes: sink Vec[byte]) -> String ! JsonStringError`
  consumes the input. It validates **all** UTF-8 first, then applies
  `decodeString`. Therefore invalid UTF-8 takes priority even over an
  earlier grammar error. Use `decodeString` for already valid text.

Each call takes linear time and O(n) output storage; it may allocate and
is not an input-size limit. Encoding appends runs of unescaped bytes.
Decoding writes scalars into a single growing byte vector and consumes it
via `String.fromUtf8` without building a temporary string per escape.

## Errors

`JsonStringError { offset: int, code: String }` points into the original
input in **zero-based UTF-8 bytes**, including the opening quote. Missing
bytes at EOF use the input length. No partial string is returned.

| code | offset |
| --- | --- |
| `utf8` | Start of the first invalid encoded sequence, per `String.fromUtf8`. |
| `opening-quote` | Byte zero for missing or incorrect opening quote. |
| `closing-quote` | EOF after an otherwise valid prefix. |
| `control` | First unescaped control byte. |
| `escape` | Unexpected or missing byte after a backslash. |
| `hex` | First missing or non-hex digit, including in a second `\u`. |
| `surrogate` | Backslash of an unpaired surrogate, including a high unit followed by a non-low unit. |
| `trailing` | First byte after the closing quote. |

## Reproduction (repository root)

```sh
python3 -B experiments/yv-d1/json/check.py build/seed/yavo --sanitize-cc gcc
```

Use the integrated selfhost above, or omit `--sanitize-cc gcc` outside
Linux. For bootstrapping before the registry is embedded, pass the old
compiler with `--local-module`; this deliberately tests the **same**
`std/json.yv` via a project-local import and does not certify registration.
The default gate poisons local shadow files to ensure `use std/json`
actually resolves to the embedded source.

`probe.yv` is the program under test. The Python harness uses fixed vectors
and a seeded oracle to compare the exact decoded UTF-8 bytes, the canonical
JSON output, and the decode-after-encode round trip. Malformed inputs have
explicit code and offset oracles (Python's handling of lone UTF-16 surrogates
is not the contract). Coverage includes all BMP scalars, all 2,048 surrogate
units paired and unpaired, long input, malformed UTF-8 and missing bytes,
2,073 valid and 2,265 invalid tokens per executable, plus five compile
rejects for arity, argument/result types and use after consumption.

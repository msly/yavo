# normalize-timestamps

Convert one RFC 3339 timestamp per line to canonical UTC, with exactly
three fractional digits and LF. No local timezone or clock is consulted.

```sh
yavo build examples/normalize-timestamps/main.yv --release -o normalize-timestamps
printf '%s\n' '1970-01-01T00:59:59.999+01:00' '2000-02-29T23:30:00.1-01:00' | ./normalize-timestamps -
# 1969-12-31T23:59:59.999Z
# 2000-03-01T00:30:00.100Z
python3 -B examples/normalize-timestamps/check.py ./normalize-timestamps
```

`normalize-timestamps [--] [FILE|-]` reads stdin by default or for a lone
`-`. After `--`, a dash is a filename. The Python harness is test-only.

- `std/rfc3339` accepts `YYYY-MM-DDTHH:MM:SS` with an optional decimal
  fraction (1–3 digits) and mandatory `Z` or signed `HH:MM` (up to 23:59).
  Use uppercase T/Z. Both local and UTC years must be 0001–9999. No leap
  seconds, unknown offset `-00:00`, extra fractional digits or trimming.
- LF and CRLF are accepted, including across reads. A nonempty final line
  needs no terminator; bare CR is data. Empty input succeeds, blank lines fail.
- `input.readBytes` returns up to 64 KiB per call. At most 64 bytes are held
  between LFs (including optional CR; a valid timestamp needs at most 29).
  Byte 65 fails immediately, even before EOF. Shorter lines are validated
  for UTF-8 before parsing. Each good result is written before another read.
- Exit 0 on success, 1 on I/O failure, 2 on usage error and 3 at the first
  invalid record. Earlier rows remain on stdout. Diagnostics such as
  `error: line 2 byte 30 date` use one-based lines and **absolute zero-based
  input bytes**, including earlier delimiters. A missing byte points to the
  end of the record; invalid numeric fields point to the field start.

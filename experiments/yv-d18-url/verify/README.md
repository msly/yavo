# Independent URL oracle

This is a test-only Python 3.11+ runner. It launches one ordinary Yavo
program over stdin/stdout, with no sockets or external resources. Build the
probe with a compiler that embeds this checkout's `std/url`. From the root:

```sh
"$YAVO" build experiments/yv-d18-url/verify/probe.yv --release -o "$SCRATCH/url-probe"
python3 -B experiments/yv-d18-url/verify/differential.py "$SCRATCH/url-probe"
```

The 7,082 records are generated in memory. `golden.json` freezes their
input and normalized expected-output SHA256s. Running the driver without
arguments prints only the Python oracle's manifest, not a test result.
When run against a binary the driver requires exit 0, no stderr, one
terminated JSON record per input in order, and exact normalized answers.

* E: encode both path and form. Python's `quote` with an empty safe set
  implements the path policy. For forms `quote_plus` preserves `*` and
  its always-preserved `~` is converted to `%7E`.
* P/F: decode path/form. A regex rejects malformed percent triplets at
  the original percent offset before `unquote_to_bytes`. Python's strict
  UTF-8 error start is mapped back by counting raw octets and escapes.
* Q: compare the canonical query **and** the actual ordered pair list,
  independently derived using `parse_qsl` with blanks retained and only
  ampersand as separator. Errors are checked key before value in each
  field, first field first. Offsets count serialized bytes, not characters.

Coverage includes all ASCII controls including NUL, Unicode scalar
boundaries and multibyte prefixes, every escaped octet with both hex
cases, surrogates/overlong/truncated UTF-8, mixed invalid escapes, empty
and duplicate names, key-only fields, literal or escaped delimiters,
large repeated-key lists, offsets around 4 KiB and 64 KiB and deterministic
SHAKE-256 combinations. Quoted input prevents line delimiters or NUL from
being confused with transport framing.

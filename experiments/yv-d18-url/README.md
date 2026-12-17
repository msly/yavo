# YV-D18: URL components and form queries

This standard module operates on UTF-8 text components, not whole URLs.
It does not validate a hostname, parse an origin, normalize dot
segments or make any network request.

| API | Contract |
| --- | --- |
| `encodePathSegment(str) -> String` / `decodePathSegment(str) -> String ! UrlError` | Encode all bytes except ASCII letters, digits and `-._~`. Space → `%20`, slash → `%2F`, plus → `%2B`. Raw plus stays a plus on decode. |
| `encodeFormComponent(str) -> String` / `decodeFormComponent(str) -> String ! UrlError` | Form-query policy: keep ASCII letters, digits and `*-._`; space → `+`, literal plus → `%2B`, tilde → `%7E`. No newline normalization. |
| `parseQuery(str) -> Vec[QueryPair] ! UrlError` | Pass the substring **after** `?`, not the delimiter. Split on literal `&`, then first literal `=`, before decoding. Preserve duplicate keys and order. |
| `encodeQuery([]QueryPair) -> String` | Serialize in input order with `&` and explicit `=` for every pair; do not add `?`. |

For example, `tag=one+two&tag=a%2Bb&flag&=x&&empty=` yields
`[("tag","one two"), ("tag","a+b"), ("flag",""), ("","x"), ("empty","")]`.
Empty fields between separators are skipped. Missing `=` and explicit
empty value have the same representation. Encoding then parsing preserves
the list of pairs, not alternate spellings of the same query.

`UrlError.offset` is a zero-based byte offset into the **original input**.
These functions validate every percent escape in one component before
validating that component's decoded UTF-8. `invalid-escape` points to its
`%`; `utf8` points to the serialized byte that produced the first byte
of the invalid UTF-8 sequence. Thus `%FF%G0` reports
`invalid-escape` at byte 3; `v=%61%ED%A0%80` reports `utf8` at byte 5.
Query errors inspect fields in order, key before value, and are relative
to the entire supplied query. Decoding accepts either hex case; encoding
uses uppercase. Decoded NUL and control characters remain literal data,
not safe path/URI syntax. Split paths before decoding one segment at a
time, do not decode twice, and apply any application-level restrictions
to the resulting text.

## Offline verification

Use a checkout at the delivered D18 commit, the locally installed locked
Zig 0.17.1, and a scratch directory on a verified mount. Point `TMPDIR`,
`ZIG_GLOBAL_CACHE_DIR` and `ZIG_LOCAL_CACHE_DIR` there; configure
`YAVO_HOME` for that Zig. Allow peak growth **in addition** to the 3 GB and
150,000 inode floors. The compact qualification does not use remote CI
or build Full. Build from the committed seed once:

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
python3 -B tools/seed/seed.py build --require-current --zig "$ZIG" --output "$SCRATCH/d18-seed"
YAVO="$SCRATCH/d18-seed/yavo"
(cd examples/url-native-tests && "$YAVO" test --json)
"$YAVO" build examples/loopback-json/main.yv --release -o "$SCRATCH/d5-loopback"
python3 -B examples/loopback-json/check.py "$SCRATCH/d5-loopback"
```

See the verification and example directories for the independent oracle
and new URL-aware HTTP round trip. Only the example opens sockets, using
a self-created ephemeral loopback listener. No lookup or external host
is needed.

For the new example, build `examples/url-query-loopback/main.yv` to an
absolute executable path and pass it to
`python3 -B examples/url-query-loopback/check.py "$BIN"`. For the independent
oracle, see [verify/README.md](verify/README.md). The generated-C sanitizer
check emits the same probe and compiles it with
`cc -std=c17 -O1 -g -fno-strict-aliasing -DYV_ALLOC_CHECK -fno-pie -no-pie -fsanitize=address,undefined -fno-omit-frame-pointer -I compiler/runtime "$PROBE_C" -pthread -lm -o "$PROBE_SAN"`.
Set `ASAN_OPTIONS=detect_leaks=0:halt_on_error=1`,
`UBSAN_OPTIONS=halt_on_error=1` and `YAVO_ALLOC_CHECK=1` for the oracle
against that build. This does not qualify LeakSanitizer.

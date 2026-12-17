# D39: strict root selection without adopting search configuration

The only new production API is
`json.selectObjectStrict(text: str, fields: []String, maxDepth: int) ->
Vec[JsonSpan] ! JsonStringError`. It reuses the existing JSON syntax
parser and returns raw, zero-based UTF-8 byte spans with exclusive ends.

- Match **decoded**, case-sensitive keys at the root. Unknown keys and a
  second occurrence of a root key are errors at that key's opening quote,
  including raw and Unicode-escaped spellings of the same name. Nested
  objects/arrays are fully syntax-checked but not subject to the root
  whitelist or duplicate restriction.
- Output order matches the requested fields. Repeating a requested name is
  allowed and yields identical spans in all its slots. An empty request list
  accepts an empty root object and rejects any root member. An explicitly
  requested empty-string key is valid.
- An absent field yields `(-1, -1)`; an explicit `null` yields a real span.
  The caller enforces required fields and field types. The standalone
  [configuration example](../../examples/json-config-check/README.md)
  demonstrates this on an explicitly specified, size-limited input file.
- The depth-limit argument (0–128) is checked before parsing, and the
  root counts as one container. For each member, key spelling, colon and
  value syntax are checked before root key policy. Policy failure on that
  member precedes later separators/members or trailing input. If the object
  finishes without error, non-whitespace trailing data is rejected at its
  first byte. No partial strict result is returned on failure.
- The old `selectObject` and `selectObjectInto` contracts remain:
  unknown keys ignored (their values are still validated), last decoded
  duplicate wins, and failed streaming calls leave the vector empty,
  including a failure before parsing or after partially filling it.

## Reproduce on Linux

Use locked Zig 0.17.1 and matching D36 and D39 self-host compilers. D39
starts from `d730753`; the separate D37 and D38 tips are not prerequisites.

```sh
python3 -B tools/seed/agent_api_index.py --check
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py check
"$CC39" build examples/json-config-check/main.yv --release -o "$W/config-check"
python3 -B examples/json-config-check/check.py "$W/config-check"
python3 -B experiments/yv-d2-json/check.py "$CC36"
python3 -B experiments/yv-d2-json/check.py "$CC39"
```

Build the two stock Release CLIs using the same relative source and output
name in the same isolated working directory, saving the two outputs
separately after each build:

```sh
"$COMPILER" build examples/ndjson-to-csv/main.yv --release -o "$PWD/ndjson-to-csv"
```

The paired harness regenerates two 8 MiB workloads and independent Python
truth, reuses the original D9 allocator census, then measures the real CLI
with no instrumentation. Run the timing step after all other builds and
measurements finish. Replace core 8 with an available CPU on your host.

```sh
P=experiments/yv-d39-json/paired.py
python3 -B "$P" --work "$W" --counts "$CC36" "$CC39" --zig "$ZIG" > counts.json
python3 -B "$P" --work "$W" --time "$CLI36" "$CLI39" --cpu 8 --pairs 24 > pairs.json
```

The allocation census counts direct allocation requests from the emitted
application translation unit, not libc internals or peak live bytes.
Use a private scratch directory with space and inode headroom.

## Linux result and decision

Keep D39 separate from the integration line. On CPU 8, 24 interleaved pairs
for each 8 MiB fixture showed no regression for plain keys (86.81 → 84.18 ms
wall medians, paired median −2.28%). Escaped keys went from 93.81 → 103.70 ms
(paired wall +7.96%, 19/24 slower; paired CPU +7.10%, 18/24 slower). A
second set of 24 pairs on CPU 4 showed the same direction (paired wall
+7.41%, CPU +7.36%, 17/24 slower for each); the primary planned gate
already failed. All peak RSS readings were 896 KiB and the D9 allocation
counts matched exactly for both workloads. Output bytes were identical.

The configuration example passed 28 checks, the native suite 2/2,
the existing JSON oracle 2,161 cases in Debug and Release on both arms
(and ASan/UBSan for D39), with four compile rejects. The existing D9 oracle
passed all 104 checks on both arms. The old wide selector and the
streaming failure-clear behavior remain unchanged. The generated index
and Linux seed fixed point passed. No Full or CI run was requested here.

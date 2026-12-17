# D9: NDJSON → CSV, preregistered before the candidate

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

All results use the real `examples/ndjson-to-csv/main.yv`, built with the
matching compiler in Release. No alternate business code or corpus-specific path.
Baseline: `be4898cb4f00de0db3414e79dd03f6e134b4bd23`, compiler SHA256
`c6021629e93977485e2fc1958cc717718d8ff5b5ce1b5aacc8c38da034cd8072`;
Zig 0.17.1 SHA256 `58959f01285c05a74276f09327b551d42ed6006bf325a78dc661a024e314987b`.

## Locked truth, workload and decision rule

* D2's unmodified `benchmarks/yv-d2/golden.json` and its 40 checks bind
  stdout, exact errors/byte offsets, exit codes and streaming. D9's
  `golden.json` locks all eight stdin/stdout hashes before measuring.
  **Any discrepancy fails**; every run, including warmups, is checked.
* Preserve D2's 1/8/64 MiB tiles plus its 51-byte unterminated last row and
  both 4 MiB long-line cases. Reuse D8's 8,192-record CRLF input and CSV.
  New ~8 MiB Unicode/escape and wide cases use Python json+csv as the independent
  oracle. The wide case queries four fields (one absent), with 128 ignored
  nested fields and a duplicate ID. Inputs are ordinary files, not pipes;
  each child writes a real temporary file, not /dev/null. Measure process
  startup through exit, not hashing, generation, compilation or fsync.
* Linux, serial, both arms pinned to the same allowed CPU. One discarded warmup
  per arm per case, then eight pairs in AB/BA order, no trimming. A is D8.
  Summarize elapsed median, MAD and range, paired median change, wins, input
  MiB/s, and wait4 child peak RSS (median and maximum). Do not infer a speedup
  solely from allocation data or a lower RSS from fewer allocations.
* Primary: D2 64MiB. Target at least 20% lower median elapsed and at least
  7/8 faster pairs, **or** at least 30% fewer deterministic allocator calls on
  the same input in a separate instrumented run. Report all cases, including
  small inputs. Flag median elapsed >8% slower with ≥7/8 losses, or median RSS
  growth exceeding both 10% and 256 KiB, for investigation before acceptance.
  No stable useful gain: do not integrate. At most two optimization rounds.

## Offline reproduction (Linux, Python 3.11+, cc, taskset, pinned Zig)

Use separate checkouts of the commits and their respective bootstrapped
compilers. Set BASE, NEW to checkout roots, CC8 and CC9 to absolute Yavo
compiler paths, YAVO_HOME to the offline toolchain home. Use a scratch volume
with at least 3 GiB + 192 MiB available after builds. Inputs use hardlinks
only within this scratch area. No network or elevated permissions are needed.

```sh
T=$(mktemp -d "$TMPDIR/yv-d9-pairs.XXXXXXXX")
export YAVO_NO_CACHE=1
(cd "$BASE"; "$CC8" build examples/ndjson-to-csv/main.yv --release -o "$T/d8")
(cd "$NEW"; "$CC9" build examples/ndjson-to-csv/main.yv --release -o "$T/d9")
cd "$NEW/experiments/yv-d9-ndjson/bench"
python3 -B freeze.py "$T/in" "$T/d8" > "$T/verified-d8.json"
# Run after all other builds, tests and profiling jobs stop.
python3 -B paired.py "$T/in" "$T/d8" "$T/d9" "$T/raw.json"
```

Append `--cpu 7` to reproduce our pin if allowed (default: last allowed CPU).
The observer uses the D1 stdin adaptation of `tools/ci/perf_wait4.c` and
D2's exact `sample`; child RSS excludes the Python coordinator. For each
case the eight samples per executable are kept with no outlier rejection.
Reported throughput uses actual input bytes divided by median elapsed seconds.
A separate preflight checks 64 MiB under D2's 16 MiB address-space limit;
timed processes are not instrumented or capped. `other_busy_cores` is an
approximate whole-VM counter; inspect it alongside foreign builds, MAD and
pair direction, especially for short cases. `original_d8_binary` distinguishes
the recorded baseline executable from a rebuild. Do not use an executable
from a different source commit just because the outputs match.

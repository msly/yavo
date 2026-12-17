# Local `yavo fmt` time and memory

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

On quiet Linux, from a checkout containing `std`, `selfhost` and `tools/ci`, use native executables (not scripts). `D10` is the independent compiler at `6d4874b`. Choose an available logical CPU, or omit `--cpu` to inherit the current affinity.

```sh
python3 -B experiments/yv-d11-fmt/perf/run.py --yavo "$D11" --baseline "$D10" --cpu 7 > fmt-timing.json
```

The driver compiles the unmodified repository Linux `perf_wait4.c` with `cc`. Only private temporary copies are passed to the formatter. The four inputs are frozen `std/json.yv` (12,874 B), `selfhost/codegen.yv` (470,178 B) and 1,024 or 8,192 assertions (131,086 / 1,048,590 B). Each generated row is 128 bytes including LF, arithmetic, escaped quotes, UTF-8, literal `//` and a real comment. The latter pair fixes syntax density while varying size. The driver checks both generated originals and their formatted copies with D10 `check`, outside the timed region. The std and compiler sources are modules, not stand-alone programs.

Per input, preflight re-formats the result byte-for-byte, verifies a deliberate indentation change normalizes back and rejects an appended syntax error without partial stdout. Four separate fresh-process workloads rotate their starting order: print the original's formatted result (0), check the formatted copy (0), check the misindented copy (3), and check the original plus a final malformed declaration (1). Two warm rounds are discarded and seven measured rounds retained. The report lists the actual input size and SHA-256 for each mode; the clean copy's SHA-256 is also the expected formatter output digest. The driver checks each invocation's status, stdout and presence/absence of diagnostics, as well as input integrity across timed runs.

The Linux meter includes fork, exec, parsing, formatting where applicable, regular-file output and wait; Python preparation and verification are outside the interval. RSS is **per child** from `wait4`, not Python RSS, retained memory or an allocation count. Raw pairs are milliseconds and peak KiB. MAD is unscaled median absolute deviation. A build-process guard samples between rounds, not continuously. These are local warm-cache observations, not a CI claim, speedup, worst-case bound or prediction for other token densities. No production Python, C or compiler dependency is added.

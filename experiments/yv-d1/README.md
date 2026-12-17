# YV-D1: local compiler and stream experiments

Base: 985e28dcf6b1dc53277de95e7d7e3cdd9abdba2d. The branch is
`yv-d1/integration`. These additive APIs are available in YV-D1 builds;
they are not new promises made by the existing 0.6.x release. Legacy
`io.readLine`, `str.lines`, and `str.split` retain their contracts.

| Work | Source or test entry |
| --- | --- |
| Compiler lookup and phase instrumentation | [compiler](compiler/README.md) |
| Reusable stdin line storage and split scan | [io](io/README.md) |
| Borrowed text cursors | [iter](iter/README.md) |
| Yavo-only log CLI | [log-stats](../../examples/log-stats/README.md) |
| Frozen Release comparison | [benchmark](../../benchmarks/yv-d1/README.md) |
| JSON string token contract | [json](json/CONTRACT.md) |

Build with the pinned Zig, no Rust tools or production Rust code:

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B selfhost/embed_runtime.py --check
python3 -B tools/seed/seed.py build --require-current
YAVO=$PWD/build/seed/yavo
python3 -B experiments/yv-d1/integration/check_read_line.py --yavo "$YAVO"
python3 -B experiments/yv-d1/io/check.py "$YAVO" --sanitize-cc gcc
python3 -B experiments/yv-d1/iter/check.py "$YAVO" --baseline "$BASE_YAVO" --sanitize-cc gcc
python3 -B experiments/yv-d1/json/check.py "$YAVO" --sanitize-cc gcc
python3 -B examples/log-stats/check.py "$YAVO" --sanitize-cc gcc
python3 -B selfhost/bootstrap.py --tier core --baseline 985e28dcf6b1dc53277de95e7d7e3cdd9abdba2d
python3 -B selfhost/bootstrap.py --tier full --output build/yv-d1-full
```

GCC is only used for the independent Linux instrumentation of generated C.
Use the baseline compiler from the exact candidate or rebuild it at the base.
Run build validation and benchmark preparation before reserving the quiet
measurement window; never overlap a measurement with correctness builds.

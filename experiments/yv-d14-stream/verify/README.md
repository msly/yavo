# Streaming CLI and lifetime oracle (Linux)

From the repository root, use the compiler built from this checkout. Put
outputs in a fresh scratch directory. Python is a test driver only. The two
converters and the lifetime probe are native Yavo executables.

```sh
d=$(mktemp -d)
s=experiments/yv-d14-stream/verify
yavo build examples/csv-to-ndjson/main.yv --release -o "$d/forward"
yavo build examples/ndjson-to-csv/main.yv --release -o "$d/reverse"
yavo build "$s/lifetime.yv" --release -o "$d/probe"
python3 -B "$s/streams.py" "$d/forward" "$d/reverse" "$d/probe" > "$d/release.json"
```

Append `--baseline /absolute/path/to/d13-csv-to-ndjson` to the Python
command to additionally replay the D13 forward binary against the same
reverse binary and compare the file-mode witnesses. To repeat in Debug
omit `--release`; for sanitizers, build all three via `yavo emit-c SRC -o
OUT.c` then `cc -std=c17 -fno-strict-aliasing -DYV_ALLOC_CHECK -g -O1
-fno-pie -no-pie -fsanitize=address,undefined -fno-omit-frame-pointer
-I compiler/runtime OUT.c -pthread -lm -o OUT`. Set
`ASAN_OPTIONS=detect_leaks=1:halt_on_error=1` and
`UBSAN_OPTIONS=halt_on_error=1` on the harness.

The D13 oracle is SHA-pinned. The tests compare bytes, stderr and exit status,
not just JSON equality. FIONREAD forces one-byte fragments. Paused producers
do not close stdin until a complete row has appeared or a definitive error
has terminated the process. Both round trips connect live processes with
pipes. Backpressure lets the harness replace the input path before the CLI
finishes reading. A separate native handshake observes the owned file's
CLOEXEC flag and release on function return via procfs, then reuses fd 0
after both implicit Drop and explicit close of a borrowed input.

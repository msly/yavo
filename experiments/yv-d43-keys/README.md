# D43 verification

Use a Yavo compiler from D42 or this revision, with its pinned Zig. Only the
example runs in production; Python, GCC and the RSS helper are test tools.

```sh
export YAVO="$(command -v yavo)"
mkdir -p /path/on/verified/work/d43
export WORK=/path/on/verified/work/d43
export TMPDIR="$WORK"
"$YAVO" build examples/csv-group-count/main.yv --release -o "$WORK/csv-group-count"
(cd examples/csv-group-count && "$YAVO" test --json)
python3 -B experiments/yv-d43-keys/key-matrix.py "$YAVO" compiler/runtime "$WORK/keys.json"
python3 -B experiments/yv-d43-keys/oracle.py "$WORK/csv-group-count" check --work "$WORK"
gcc -O2 -Wall -Wextra -Werror experiments/yv-d43-keys/rss.c -o "$WORK/rss"
python3 -B experiments/yv-d43-keys/oracle.py "$WORK/csv-group-count" bench --work "$WORK" --meter "$WORK/rss"
python3 -B experiments/yv-d43-keys/oracle.py "$WORK/csv-group-count" bench --work "$WORK" --meter "$WORK/rss" --sizes 64 --rounds 3 --groups 32768
```

Key probes independently check/emit/run successful Map and Set programs;
failures must match the compiler's expected error code without emitted C.
The black-box oracle uses Python's public CSV codec and a Python tuple
counter; it compares complete rows in exact order and never implements the
production CSV parser. For the benchmarks a small native helper measures
only the child program's RSS, not the Python driver or pipe producer. The
benchmarks regenerate a deterministic file one size at a time.

# Explain the D16 decode hot path (not the Release benchmark)

Use the generated D16 and D17 C from `yavo emit-c examples/base64/main.yv`
with the unchanged runtime header. Produce a separate diagnostic fixture:

```sh
python3 -B - <<'PY'
import base64, hashlib
data = hashlib.shake_256(b"Yavo D17 profiling only; timed fixtures unchanged").digest(64*1024*1024)
open("diagnostic.b64", "wb").write(base64.b64encode(data))
PY
cc -std=c17 -O2 -g -pg -fno-strict-aliasing -I "$CHECKOUT/compiler/runtime"   "$D16_C" -pthread -lm -o baseline-pg
taskset -c 7 ./baseline-pg decode diagnostic.b64 >/dev/null
gprof ./baseline-pg gmon.out >gprof.txt
cc -std=c17 -O2 -g -fno-strict-aliasing -I "$CHECKOUT/compiler/runtime"   "$D16_C" "$CHECKOUT/experiments/yv-d17-base64/profile/alloc-count.c"   -Wl,--wrap=realloc,--wrap=malloc,--wrap=calloc,--wrap=free -pthread -lm -o baseline-alloc
./baseline-alloc decode diagnostic.b64 >/dev/null
```

The sampling build uses GCC profiling instrumentation; its wall-clock time
is not a benchmark, and an inlined callee is attributed to its caller.
The linker probe counts application-visible C allocation requests, not
internal libc allocations, resident bytes, or system calls. Run the same
allocation probe with `D17_C` before comparing allocation counts.

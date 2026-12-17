# Native comparison gate (Linux, offline)

Start with D21 and D22 selfhost executables and the locked Zig installed
under `YAVO_HOME`. Use local, writable `ZIG_GLOBAL_CACHE_DIR` and
`ZIG_LOCAL_CACHE_DIR`; pass an existing scratch directory with budget
for Zig compilation. From the repository root:

```sh
python3 -B experiments/yv-d22-compare/native/check.py "$OLD" "$NEW" \
  --scratch "$SCRATCH" > "$SCRATCH/native.json"
```

The runner checks both originals, both minimal repros, and an
instantiated generic fed from boxed fields. It requires D21 to pass
check and emit-c, emit identical C from build, and fail in the native C
toolchain (exit 4, invalid operands). D22 must reject the same operator
(exit 1, E0501) with identical text across check, emit-c and build,
identical check/build JSON, and no generated C or executable.

Only `valid.yv` is executed, by explicit argv in private scratch.
Both compilers must emit identical C, build successfully and print the
expected results. Values with distinct labels compare equal by Ord;
the labels themselves compare unequal. Boxed interface calls, generic
Eq/Ord and ordinary comparable values run without opening any sockets.

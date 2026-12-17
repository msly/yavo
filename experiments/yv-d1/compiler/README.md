# D1: compiler phases (Linux x86-64)

This isolates the compiler change from the I/O and library work. Use the
compiler-only tree with a common runtime, not mixed snapshots from later
integration. Run from the repo root with the locked Zig installed, no competing
builds and fresh output directories. These local tools use the same `CC_FLAGS`
for both arms; they are neither portable release binaries nor new seeds.

```sh
b="$PWD/build/d1-prep"; mkdir -p "$b"
z="$HOME/.yavo/toolchains/zig-x86_64-linux-0.17.1/zig"
"$z" cc -std=c17 -fno-strict-aliasing -DYV_ALLOC_CHECK -O2 -s \
  -I compiler/runtime selfhost/seed/yavo-selfhost.c -o "$b/s0"
(cd selfhost && "$b/s0" emit-c main.yv -o "$b/new.c")
python3 -B experiments/yv-d1/compiler/measure.py --tools "$b/tools" \
  --prepare selfhost/seed/yavo-selfhost.c "$b/new.c"
python3 -B experiments/yv-d1/compiler/regression.py "$b/tools/baseline" "$b/tools/candidate"
(cd selfhost && "$b/tools/candidate" emit-c main.yv -o "$b/fixed.c")
cmp "$b/new.c" "$b/fixed.c"
python3 -B experiments/yv-d1/compiler/measure.py --tools "$b/tools" \
  --output "$b/results" --rounds 5
```

The original seed is from `985e28dc`. The compiler-only change is the patch
`perf(selfhost): narrow function searches and index non-generic instances`.
If a later tree has regenerated its seed, use those **original** inputs above.
`--mode frontend` and `--mode build` may run separately with different outputs.

The workload deliberately stresses lookup: 48 modules × 25 functions, repeated
names across files, a type-only module and a main entry. All methods and free
functions are appended in file order by the parser. Lookups lower-bound the
file, duplicate detection scans only the current file and ordinary instance
lookup uses one integer per declaration. Generic type comparisons, declaration
order, diagnostics and emission order remain intact. This is not a log-analysis
or application throughput result. Both Release builds must print `2232`.

### What the numbers mean

- Alternate A/B then B/A, at least five rounds. Reject observed foreign builds,
  changed generated C, different Release binary bytes across lanes and cache
  states for the same edit, failed commands and changed application output.
- `check` and `emit-c` start fresh processes over identical files. Neither
  caches front-end work and **both generate C**. No OS cache flush. Compare
  unmodified binaries for total time and instrumented ones for stage attribution.
- `build --release --emit-c ...` disables Yavo executable memoization. Cold =
  new empty Zig global/local directories for each sample. Warm = one untimed
  build and a private cache pair per lane, then a source-line shift each round.
  Source locations must change generated C, without changing the output oracle.
  Warm therefore measures edits, not an identical executable memo hit.
- `probe.py` adds monotonic timestamps to **disposable compiler C copies**,
  not the seed or runtime. It fails closed on ambiguous anchors or invalid traces.
  Direct intervals: `load_parse` = loadProgram including imports but not the
  initial entry read; `registration` = generateWithGraph entry through interface
  checks; `check_and_emit_bodies` = instance loop through finishConcreteTypes;
  `c_finish` = declarations, assembly and graph teardown; `zig_cc_link` = child
  launch to return. Body checks and body C production are interleaved, not
  estimated by subtracting one command from another. `other` includes startup,
  source I/O, driver work, export and cleanup.
- `report.json` contains per-sample elapsed and stage milliseconds, Linux wait4
  high-water RSS in KiB (not concurrent process sums), hashes, host and load,
  and medians, min/max and median absolute deviations. `raw/` contains meter
  receipts including local paths. A faster stage is not a claim about total
  build time or performance on another host.

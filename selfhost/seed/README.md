# Compiler seed

`yavo-selfhost.c` is the C that the Yavo-written compiler (`selfhost/*.yv`) emits for its
own sources. With the pinned Zig (`compiler/toolchain.lock`) it is enough to build the whole
compiler: **no Rust, no Cargo.** `SEED.json` records the seed hash, the hash of every compiler
module, the runtime header hash, the Zig version and the compile flags.

## Build without Rust

```sh
python3 tools/seed/seed.py build --require-current     # installs the pinned Zig if needed
```

The script verifies the inputs, builds S0 from the seed, lets S0 emit C (`c1`) from the sources,
builds S1 from `c1`, lets S1 emit `c2`, builds S2 from `c2`, and requires `c1 == c2` and
`S1 == S2` (the fixed point). `--require-current` also requires `c1` to equal the committed seed.
It then smoke-tests S1 (`check`, `run`, and `build` of the compiler itself). The compiler is
written to `build/seed/yavo-selfhost` with a `receipt.json`. Every child process runs with a
PATH from which any directory containing `cargo`, `rustc` or `rustup` was removed.

`python3 tools/seed/seed.py check` is the fast gate (hashes only, no build).

## Optional host runtime warmup

Zig normally reuses its global cache across builds. To pay the first-use cost
while preparing a fresh workstation, run these commands from the repository root.

```sh
python3 tools/seed/seed.py install-zig
python3 tools/seed/warm_zig.py
```

Use `--mode debug` or `--mode release` to prepare a single mode. On Windows,
use `python` if that is the installed interpreter. The command compiles and
runs a temporary empty C program with the pinned Zig. It keeps the default
global directory or the caller's `ZIG_GLOBAL_CACHE_DIR` and discards the local
cache and executable. Keep the same global directory for later builds.
Normal builds require no warmup command. Running it before every build adds
work. The [Native Core snapshot policy](../../docs/zig107-runtime.md) is
separate from Yavo's opt-in same-output cache.

## Emission protocol

The generated C embeds source paths exactly as passed on the command line. The seed is
therefore always made like this: copy the module files unchanged into one directory, make it
the working directory, run `emit-c main.yv -o <output>`. Any other invocation produces a
different (equally valid) C file and will not match the seed.

Since phase B batch 28, `selfhost/bootstrap.py` also starts from this seed: it builds the seed
compiler with the pinned Zig and uses it to compile stage1. Since batch 32, daily Core
validation also runs without Rust. Production Full also runs from the C seed. Only the manual historical comparison uses stage0. The current sources may therefore use a feature only after a seed that
implements it has been committed. When a runtime-header change stops the old seed from building,
start from an existing compiler with `seed.py update --from-compiler PATH` (and
`bootstrap.py --seed-compiler PATH`).

## Daily use

`python3 tools/seed/seed.py build` leaves `build/seed/yavo` (the same binary is also named
`yavo-selfhost`). If the pinned Zig is missing, `python3 tools/seed/seed.py install-zig` installs
it under `YAVO_HOME` (default `~/.yavo`) after a SHA-256 check. `--with-apps` additionally builds
and runs the three example applications with the new compiler.

| Command | Yavo compiler (`yavo`) | Still only in the Rust stage0 |
| --- | --- | --- |
| `check <f.yv> [--emit-c out.c] [--json \| --json-diagnostics]` | yes | |
| `emit-c <f.yv> -o <out.c>` | yes | |
| `build <f.yv> [--target name] [--emit-c out.c] [-o out] [--release] [--json \| --json-diagnostics]` | yes, six explicit targets | |
| `run <f.yv> [--target name] [--release] [--json \| --json-diagnostics] [-- args]` | yes, matching OS and CPU | |
| `toolchain [status]` | yes, reports the path build and run would start | |
| `help`, `-h`, `--help`, `--version`, `-V` | yes | |
| `verify <f.yv> [options]` | yes, [evidence and exit codes](../README.md#verify) | |
| `fix <f.yv> [--dry-run] [--json]` | yes, [verified single-file repairs](../README.md#fix) | |
| `allocations FUNCTION --file main.yv [--json]` | yes, [allocation effects](../README.md#allocations) | |
| `toolchain install` | use `python3 tools/seed/seed.py install-zig` | in-compiler installer |

For example, `build/seed/yavo check main.yv --emit-c main.c --json` checks the
project and creates a fresh C file from the same compilation. A frontend error
returns 1. An existing output or another write error returns 3, even when stdout
contains a successful frontend JSON document. [Check export contract](../README.md#export-c-during-check).

`build/seed/yavo build main.yv --emit-c main.c -o app` exports the C used for
the native program. The C must have a fresh path and survives backend failure.
Windows Debug also checks the PDB path for collisions. Use
`--target x86_64-windows-gnu` to produce a Windows executable from another host.
[Supported target names](../README.md#explicit-build-targets).
[Native build export](../README.md#export-c-during-native-build).

For native execution, `build/seed/yavo run main.yv --target aarch64-macos -- arg`
selects the arm64 macOS target and passes `arg` to the user program. A host
mismatch exits 2 before reading the source. [Run targets](../README.md#explicit-run-targets).

Build/run JSON uses the same first-error frontend schema and source snapshots as
check. A success object precedes native compilation; the final exit status still
reports backend, program or cleanup failure. Run appends the program's raw stdout
after the JSON object and its LF, while stdin, stderr and arguments remain raw.
See the [CLI contract](../README.md#native-buildrun-json-and-process-streams).

The Yavo compiler never delegates to the Rust compiler: its only backend is the pinned Zig, and a
`YAVO_CC` override is refused. A construct it does not support is reported with `U0001`; some
unsupported syntax can still be reported as an ordinary syntax error, so a syntax error
on code that is valid per `docs/semantics.md` can mean
"not implemented yet". Remaining commands and options move into the Yavo compiler in phase B.

## Changing the compiler

The seed compiler can only compile what it understands. So a change is made in two steps:

1. Implement the new feature in the compiler **without using it** in the compiler's own
   sources. Run `python3 tools/seed/seed.py update`, which builds from the current seed, requires
   the fixed point and rewrites `yavo-selfhost.c` and `SEED.json`. Commit sources and seed together.
2. In a later commit the compiler's own sources may use the new feature; run `update` again.

A seed update records the hashes of the compiled snapshot and checks that the working
compiler sources and runtime header still match before writing the seed manifest.
A change to any compiler module, to `compiler/runtime/yavo_rt.h` or to the Zig version makes the
seed stale, and `seed.py check` (and CI) fail until `update` has been run and committed.
If the seed can no longer build the sources (a feature was used too early), go back one commit,
or run `update --from-compiler <path>` with any working Yavo compiler to start from it.

## Relation to the Rust stage0

The Rust compiler (`compiler/`) is frozen and is only a reference for behavior and for the
differential checks (see HANDOFF.md). It is no longer needed to build the Yavo compiler.

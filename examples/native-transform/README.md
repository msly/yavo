# Experimental trusted local C transform (Linux)

This is a narrow native extension, not a stable FFI, package registry, TLS
implementation, or native-code sandbox. It demonstrates ordinary user modules
calling selected C functions in the same process without editing generated C.
A trusted build caller supplies both the binding names and local objects.

## Contract

`use std/native` admits the checked operation:

```text
native.transform(symbol: str, input: []byte, output: inout Vec[byte], limit: int) -> int ! native.Error
```

The symbol must be a literal ASCII identifier explicitly allowed by the
invocation (prefix `yavo_native_`, at least one following character,
maximum 96 bytes). The grant applies to the whole loaded source graph, not to one module; the caller must trust the code it chooses to build. It is not a runtime lookup, callback, or arbitrary pointer.
See the ordinary module [codec.yv](codec.yv). Usual ownership rules apply:
input is borrowed for this call; output must be an exclusive mutable variable
or field, not aliased with the input or another active view; later arguments
cannot move its owner. On success, the return value is the new output length.

The C adapter's exact experimental ABI is:

```c
#include <stdint.h>
int32_t yavo_native_example(const uint8_t *input, uint64_t input_len,
                            uint8_t *output, uint64_t output_capacity,
                            uint64_t *written);
```

No ownership crosses the boundary. C must respect lengths, write only within
`output_capacity`, never modify input or retain, free or reallocate any
borrowed pointer, and return synchronously. Zero means success and requires
setting `*written` to a length no larger than capacity; any other int32 status
becomes `.External(code)`. Missing or excessive written length is
`.InvalidLength`. Invalid bounds (input or limit outside 0..16 MiB) or
overlap are `.InvalidBuffer`. Both pointers are non-null even with zero
length; zero length must not be dereferenced. Error leaves the output's
**visible length zero** and its capacity available for reuse. The runtime
zeros the requested output range before C executes, so a claimed but unwritten
byte is zero, not uninitialized or stale data. This cannot verify that C
computed the correct result, stayed within bounds, retained no pointers, or
will return. It is trusted native code with the process's full OS permissions.
OOM, panic, foreign abort, longjmp, signals, thread interactions and C-side
resource ownership retain their actual behavior; they are not made recoverable
by this Result. Reusing output can avoid reallocation, but the initialization
writes cost O(limit), and external allocations are unknown.

Use fixed-width ABI types, not C `long` or `size_t`. The zlib adapter has
local `uLong` / `uLongf` variables and checks the 1 MiB contract before
conversion, avoiding casting the written-length pointer to another layout.
Win64 has a 32-bit `unsigned long` despite 64-bit pointers. The ABI probe
compiles per target; only the Linux builder is implemented and supported.

## Explicit build

Prepare the adapter objects yourself with the locked Zig toolchain. From the
working directory containing your source and objects:

```sh
zig cc -O2 -c reverse.c -o reverse.o
zig cc -O2 -c xor.c -o xor.o
zig ar rcs independent.a xor.o
yavo native-build main.yv -o example \
  --bind yavo_native_reverse --bind yavo_native_xor \
  --bind yavo_native_long --bind yavo_native_unset \
  --bind yavo_native_partial --bind yavo_native_zero \
  --object reverse.o --object independent.a
./example
```

This command has intentionally limited syntax: one ordinary source entry,
a new relative output path, 1..16 distinct bindings and 1..8 explicit
relative object paths with `.o` or `.a` suffixes. No source-supplied flags,
manifest fields, response files, external execution of build scripts, registry
or downloads. The compiler uses the normal source loader and locked native
Zig Release backend. Ordinary `check`, `emit-c`, `build`, `run`, `test`
and project commands do not grant any bindings; source using an unbound
transform is rejected. The experimental command does not run the executable
or enable source-free checker/test/build integration for native bindings.

Objects are read through a fixed, explicitly owned `fs.Dir` rooted at cwd;
`fs.readDirBytes(dir, relativePath, limit) -> Vec[byte] ! fs.ReadError` shares
the existing secure directory read and its errors, but supports binary data
and a 16 MiB upper bound (text remains limited to 2 MiB). Linux openat2
rejects traversal, symbolic links, mount crossing and nonregular entries or
multiple hard links. It checks file identity metadata before/after the single
read; each object is copied to private fixed names, with a total 32 MiB input
limit. Standalone objects must be host ELF64 little-endian relocatables;
archives must have ordinary archive magic, not thin archives. Zig validates
the selected archive members, target and symbols. This is not an all-files
atomic snapshot or proof of the ABI of a third-party object. Native inputs are
trusted, including their constructors and link-time metadata; no arbitrary
source-provided symbolic names are forwarded as linker options. Put a local
copy of an explicitly chosen system archive under cwd before building.

The driver does not use the ordinary same-output cache or forward caller paths
to Zig. It compiles in private scratch, and uses the existing project
publication mechanism with the fixed output parent directory. It publishes a
complete new executable (Linux O_TMPFILE/linkat), never overwrites an existing
entry or falls back to unlinking it; including existing source, hard link or
dangling link. Unsupported filesystem/kernel/host fails rather than replacing.
Ordinary build output semantics are unchanged. Known normal and error paths
remove private intermediates; panic/kill or a cleanup failure has the same
limitations as the current driver.

## Validation

Run the offline black-box fixture from checkout using a matching seed-built
compiler and the installed lock-version Zig (in its normal YAVO_HOME layout);
all test outputs go into a new directory:

```sh
python3 -B examples/native-transform/check.py \
  --compiler /path/to/yavo --zig /path/to/toolchains/zig-x86_64-linux-0.17.1/zig \
  --work /path/to/new-output
```

Add `--base /path/to/old-compiler` to check the previous rejection.
For independent zlib roundtrips, pass both `--zlib-archive /path/to/libz.a`
and `--zlib-include /path/to/headers` (already installed, no download).
The test uses actual two-library object/archive linking, 128 calls per
transform, zero/max/invalid capacity, error/false written length, borrow and
link rejects, no-clobber output, object change and the ordinary build path;
zlib adds empty, UTF-8 CSV, NUL-bearing binary, truncated, malformed,
trailing and insufficient output, plus Python zlib as an independent oracle.
No throughput or cross-platform native execution claim.

For independent actual generated-C ASan/UBSan and direct ABI guard (foreign
compile/link only), use the same compiler with an installed C sanitizer
toolchain and the explicitly chosen local zlib development inputs:

```sh
python3 -B examples/native-transform/sanitize.py \
  --compiler /path/to/yavo --zig /path/to/locked/zig --cc /usr/bin/gcc \
  --zlib-archive /path/to/libz.a --zlib-include /path/to/headers \
  --work /path/to/new-audit
```

This copies only the test client and the existing compiler module list into
its private working directory; it runs the **same checked generator**, emits
unchanged C and links it for the independent sanitizer with no generated-code
edits. The actual product native-build test continues to use locked Zig.
LSan is reported separately and is not assumed to work in restricted ptrace
environments. Precompiled third-party archives themselves are not instrumented.

## Experimental explicit C-only emission

A trusted caller needing a different platform's existing C toolchain may
request the exact same checked source generation without granting any
object or linker authority:

```sh
yavo native-emit-c main.yv -o new.c --bind yavo_native_reverse
```

The command uses the same explicit `--bind` and `--resource` grammar,
grant scope, duplicate/overlap restrictions and checked emitter as
`native-build`. It accepts 1..16 explicit bindings and **no** native
objects, linker options, response files, source- or environment-driven
bindings. Ordinary commands remain unbound. It creates a new C file
using the ordinary `emit-c` no-overwrite boundary. An external build
must explicitly select a trusted ABI-compatible adapter, exact matching
`compiler/runtime/yavo_rt.h`, and a supported C toolchain and flags. The
emitter does not validate any foreign object, authorize an arbitrary
library, start the linker, or claim the resulting binary is portable.
This is an experimental C emission interface; native-build itself still
supports only Linux ELF64. Platform compilation and execution must be
verified separately. Like all native code, the chosen eventual adapter runs
with full process authority.

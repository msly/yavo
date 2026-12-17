# D4 process capture: Linux runtime audit

Build from the repo root into an existing isolated scratch mount with at least
3 GiB headroom. Both executables below are local test fixtures. Do not use
`-DNDEBUG`: the probe and the child deliberately assert their checks.

```sh
set -eu
t=experiments/yv-d4-process-runtime
b=$(mktemp -d "${TMPDIR:-/tmp}/yv-capture.XXXXXXXX")
gcc -std=c17 -O2 "$t/child.c" -o "$b/child"
gcc -std=c17 -O2 -DYV_ALLOC_CHECK -pthread "$t/probe.c" -lm -o "$b/probe"
gcc -std=c17 -g -O1 -DYV_ALLOC_CHECK -pthread -no-pie \
    -fsanitize=address,undefined -fno-sanitize-recover=all \
    -fno-omit-frame-pointer "$t/probe.c" -lm -o "$b/probe-san"
(cd "$b"; timeout 25 ./probe ./child)
(cd "$b"; ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
    timeout 25 ./probe-san ./child)
```

Expected on Linux at runtime header SHA-256
`7d391a3d352c2d7554bc9ec5a03f141b255e273146c4ded12b757e9fe65f3cf7`
with only stdin/stdout/stderr open, for **each** pass:

```text
captures=161 workers=4 groups=2 fd=3->3 wait=ECHILD allocs=946 live=0 yv=0
```

The check compares FD counts rather than assuming three, and counts owned
heap blocks, not RSS. The raw malloc/calloc/realloc/free instrumentation only
covers calls made in this header, not libc internals or the child. Independent
YV_ALLOC_CHECK accounting must also balance. LeakSanitizer was blocked in
the traced test environment; ASan/UBSan with leak detection disabled is not
a LeakSanitizer pass. On a compatible host re-run with `detect_leaks=1`.

- Empty stdin, literal metacharacters, explicit environment, byte-exact binary
  prefixes including NUL, exact-cap vs cap+1, 0 and 8 MiB limits, nonzero
  exit after 4 MiB on stderr **before** 4 MiB on stdout.
- Timeout with both descriptors closed, and with both continuously producing.
  Error cases include invalid inputs and setup failure after previous output
  was retained. A local read fault after partial output proves that supervision
  returns Io(-EIO) and clears both vectors/flags, unlike launch Io(+ENOENT).
- In a test-only Linux subreaper, verify the exact grandchild PID was killed
  by SIGKILL, both after leader success and on timeout. The harness, not the
  production runtime, joins the adopted grandchildren. Normal process group
  cleanup does not cover a process that explicitly leaves its group.
- Close fd 0/1/2, then capture. Four concurrent workers each repeat 12 triples
  of over-limit output, signal exit and launch failure. Assert no FD growth,
  no unreaped direct children or remaining live allocations after each phase.

The runtime shares the direct launch path with runWith. No shell is selected
implicitly. Windows capture requires a path with a separator and an explicit
case-insensitive `.exe` suffix. A caller can still explicitly invoke an
interpreter; that program controls its own semantics. Only Linux execution
is tested here. Windows x64 and macOS arm64 cross-compilation alone does not
verify native draining or cleanup.

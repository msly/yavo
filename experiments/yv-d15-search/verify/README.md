# Single-open yv-search compatibility oracle (Linux)

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Use two checkouts: D14 at `07df30b73f6192d9492827e860adeb9c4b6303ec`
and the candidate. Use each checkout's matching self-hosted compiler (the
embedded modules differ). Run as a non-root user with procfs, Python 3.11+,
GCC and prlimit. From the candidate directory, with `old`, `old_yavo` and
`new_yavo` set to absolute paths:

```bash
set -eu
out=$(mktemp -d "$PWD/yv-d15-check.XXXXXX")
s=experiments/yv-d15-search/verify
san() {
    "$1" emit-c "$2" -o "$3.c"
    cc -std=c17 -fno-strict-aliasing -DYV_ALLOC_CHECK -g -O1 -fno-pie -no-pie \
      -fsanitize=address,undefined -fno-omit-frame-pointer -I compiler/runtime \
      "$3.c" -pthread -lm -o "$3"
}
build() {
    "$1" build examples/yv-search/main.yv --release -o "$out/$2"
    "$1" build examples/yv-search/main.yv -o "$out/$2-debug"
    san "$1" examples/yv-search/main.yv "$out/$2-san"
}
(cd "$old"; build "$old_yavo" base)
build "$new_yavo" candidate
san "$new_yavo" "$s/offset.yv" "$out/probe"
export ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1
for suffix in '' -debug -san; do
    limit=--limited
    if test "$suffix" = -san; then limit=; fi
    python3 -B "$s/search.py" "$out/base$suffix" "$out/candidate$suffix" \
      "$out/probe" "$out/result$suffix.json" $limit
done
```

The adapter is always instrumented. It checks both public APIs inside
the candidate against strict Python UTF-8 decoding, including absolute
first-error offsets and the complete bytes before an invalid scalar. The
CLI still reports the error kind and path only. LeakSanitizer is disabled;
the descriptor checks are not a claim about all possible leaks.

* The old D3 executable suite and its independent frozen golden suite are
  SHA-pinned. The optional address-space/FD/stack checks apply to small
  records, not to ASan. D3's observer strips YAVO_* overrides from children.
* Both binaries must separately satisfy the same stable-file oracle for
  rows and counts at default, explicit j1 and j4. Check the exact bytes,
  stderr order and status, not just the number of matches. The report stores
  hashes for large outputs and one witness per set of identical outcomes.
* The driver stalls stdout using a 4 KiB pipe. It inspects file identity,
  descriptor positions and task counts twice while blocked. In a full
  four-job window the first four files are paused in their first blocks;
  job five was classified, not yet opened. Replacing it by a symlink or FIFO
  must fail at open, without losing earlier output or later ordered errors.
  A blocked unterminated last row must not retain the input descriptor.
  A separate run closes the pipe after consuming exactly 4096 bytes.
* One deliberate difference: after the first block, replacing the open
  file's pathname with a new regular file supplies D3's tail from the
  replacement, but the candidate must finish the original inode. This is
  not a snapshot guarantee for in-place updates or ancestor substitutions.
  Timeouts and bounded-window samples are evidence, not a deadlock proof.

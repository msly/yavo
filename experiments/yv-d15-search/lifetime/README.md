# D15 · Input ownership and release

Run on Linux x64 from the repository root with the pinned Zig toolchain
available to the official compiler. Use absolute paths to the compiler
and fresh output directories. D14 supports only the first command.

```sh
d=$(mktemp -d)
s=experiments/yv-d15-search/lifetime
sh "$s/run.sh" "$PWD" "$YAVO" "$d/normal" read
sh "$s/run.sh" "$PWD" "$YAVO" "$d/blocks" readBlock
```

A quick test is `(cd "$s" && "$YAVO" test --json input_test.yv)`.
The full driver runs the same source for each policy by substituting only
the public text-read function name in scratch. The ordinary raw API
(`readBytes`) still handles acknowledgments and attempts to mix modes.

- Nine compile failures pin the diagnostic code and line. These cover
  moving out of a borrow, aliasing two mutable arguments, use after a
  sink or assignment, cloning directly and via three containers, and
  sending a mutable borrow to a thread. The generic E0401 advice to
  clone is not actionable for this type: clone itself is rejected.
- Four scoped workers independently open distinct regular files. They
  reborrow, move, pass to a sink and return with one byte of a UTF-8
  scalar pending. For each of 300 rounds, the parent checks the child's
  descriptors **while it is alive**: exactly four independent CLOEXEC
  files at position 4, then only stdin/stdout/stderr. Three descriptors
  after release is not an inference from process exit. The four paths
  (normal early return, failing try, explicit repeated close across a
  reopen, and repeated EOF) each run 300 times. This exceeds the 256
  live slot cap even for a leak confined to one path. Closing the borrowed
  stdin by Drop must leave it usable at the next barrier.
- Malformed and incomplete UTF-8 propagate at byte offsets 7 and 3.
  The Linux link wrapper additionally injects EIO after 4 bytes for
  read, or after 4 plus a short 2 bytes for readBlock. These physical
  offsets include the pending scalar. A close error (EINTR) at delivered
  offset 3 immediately reuses the descriptor; another close or Drop
  must not affect its replacement. Counters verify 300 failed reads,
  300 successful closes by Drop and 300 failed explicit closes.
- The FD and malformed-input oracles run against native Release and
  GCC ASan/UBSan with RLIMIT_NOFILE=12. Injection is sanitizer-only.
  The compiler's allocation checker is enabled. LSan is disabled on
  this host; no claim about leak sanitizer, data races, panic unwinding,
  or arbitrary direct mutations of Input fields is intended.

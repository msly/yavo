# Independent Base64 executable oracle (Linux)

This is a test driver, not part of the CLI or library. Run from the repo
root with Python 3.11+, GCC, util-linux `prlimit`, and `YAVO` pointing to
the matching bootstrapped compiler. Use a fresh directory for each run.

```sh
set -eu
out=$(mktemp -d)
src=examples/base64/main.yv
verify=experiments/yv-d16-base64/verify/check.py
"$YAVO" build "$src" -o "$out/debug"
"$YAVO" build "$src" --release -o "$out/release"
"$YAVO" emit-c "$src" -o "$out/base64.c"
gcc -std=c17 -g -O1 -fno-strict-aliasing -DYV_ALLOC_CHECK -fno-pie -no-pie \
    -fsanitize=address,undefined -fno-omit-frame-pointer -I compiler/runtime \
    "$out/base64.c" -pthread -lm -o "$out/san"
for mode in debug release; do
    python3 -B "$verify" "$out/$mode" "$out/$mode.json" --limited
done
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
    python3 -B "$verify" "$out/san" "$out/san.json"
```

* Freeze [RFC 4648 §10](https://www.rfc-editor.org/rfc/rfc4648.html#section-10)
  vectors, all octets, and deterministic SHAKE-256 samples around raw and
  encoded 64 KiB boundaries. Test both directions and all four mode
  combinations via file and pipe. The reference is Python `base64` with
  strict decoding **and** an exact re-encode: strict decoding alone need
  not reject nonzero unused bits, mixed alphabets or redundant padding.
* Independently specify bad inputs, first byte offsets, error class,
  validated output prefix and exit code. Include every nonzero value of
  the low four or two tail bits. Check diagnostics byte-for-byte, not just
  status. The two literal file names after `--` also test option boundaries.
* Reuse D14's hash-pinned Linux pipe helpers. For short reads the producer
  waits until the pipe is drained before writing again. Exercise every
  two-way split of small cases, bytewise and irregular fragments, premature
  EOF detection, and definitive errors with the producer still open.
  Induce EPIPE, ENOSPC, EAGAIN after an incomplete tail, EISDIR and open
  failure; the write error wins if even the valid prefix cannot be sent.
* Link two unmodified executables by a kernel pipe, compare every byte of
  16 MiB + 1 against the original and require both processes to succeed.
  `--limited` caps each of those two processes to a 12 MiB virtual address
  space (not RSS). The Python test driver may hold whole fixtures in
  memory. Don't cap ASan's shadow address space. No LeakSanitizer claim.
* A fresh JSON witness binds the executable, driver and D14 fixture by
  SHA256 and records per-case input/output hashes, status, stderr, argv and
  split sizes. For a pipeline the input is the original raw byte stream;
  for a write to `/dev/full` no stdout capture is possible.

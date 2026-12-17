# YV-D1: reuse stdin line storage

Experimental API: `io.readLineInto(line: inout String) -> bool ! io.Error`.

```yv
use std/io
fn main() {
    var line = String{}
    loop {
        let has = io.readLineInto(&line) catch _ {
            eprintln("input failed")
            return
        }
        if !has { break }
        println(line)
    }
}
```

* Reads **stdin** through the same locked scanner and 64 KiB lookahead as
  `io.readLine()`. UTF-8 is validated for the complete line. LF and CRLF are
  removed; a lone CR or a final unterminated line is retained. An empty
  line returns `true`, an empty stream or end after a final LF returns
  `false`. The caller-owned String is emptied on EOF or error.
* Errors use the existing `io.Error`: `.Utf8(offset)` reports the first
  malformed sequence's **zero-based byte offset within the current line**;
  `.Io(code)` reports the OS error. Already-consumed input is not rewound.
  No partial or invalid text is exposed as a String.
* No global borrowed buffer or escaping view. A live view into the String
  prevents mutation. The storage is reused and may grow; it retains capacity
  for the largest previous line until dropped/replaced. Cost is proportional
  to the longest line, not a hard byte limit. `yavo allocations` must report
  `may_alloc`, not `no_alloc`. The scanner still copies each consumed chunk
  from the input buffer to owned storage and validates its bytes.
* The old `lines()`/`split()` produce a Vec **of borrowed views**, not copies of
  every substring. The eager Vec itself still allocates. The runtime now
  shares the byte-span search in `find` and `split`; `split` preserves
  empty pieces and non-overlapping matching, including zero bytes. An
  empty delimiter yields one piece containing the full source. No new
  complexity bound is claimed for adversarial multi-byte separators.

From the repository root, using an **integrated** compiler with both the
runtime and self-host bindings (do not use a pre-D1 release binary):

```sh
python3 -B experiments/yv-d1/io/check.py "$YAVO" --sanitize-cc gcc

d=$(mktemp -d)
gcc -std=c17 -DYV_ALLOC_CHECK -Icompiler/runtime -pthread -O1 -g \
  -fno-omit-frame-pointer -fno-pie -no-pie -fsanitize=address,undefined \
  -fno-sanitize-recover=all experiments/yv-d1/io/runtime_probe.c -lm -o "$d/probe"
ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 "$d/probe"
```

The C probe targets Linux and directly counts realloc calls **in the
runtime**, not libc startup, Zig, or the whole application. Its identical
100,000 × 32-byte fixture aligns records to the scanner's read size. The
legacy reader and the reusable reader both validate all 100,000 records;
only the former drops its storage after each record. On Linux x64 this
produced 100,000 versus 1 line-buffer growth calls and zero remaining
blocks. This is a focused allocation test, not a latency or RSS estimate.
The probe also checks partial non-blocking reads, mixed readers, 1 MiB+
lines and 132,255 find/split cases against an independent scalar reference
including exact source addresses.

The Python gate runs the public Yavo probe with 11 byte-exact streams in
Debug and Release, and checks 10 compile-time diagnostics. On Linux the
optional GCC flag reruns the 11 streams with generated C under ASan and
UBSan and verifies both sets of instrumentation symbols.

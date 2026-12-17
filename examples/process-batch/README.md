# process-batch

Run a finite list of local programs and emit one NDJSON record per command,
in **input order**. Requires YV-D6 with `std/args` and `std/procbatch`; the CLI
uses only public Yavo APIs. Python is only a test driver and a local fixture.

```text
usage: process-batch [-j N | --jobs N] [--timeout-ms MS] [--limit-bytes B] -- PROGRAM [ARG...] [::: PROGRAM [ARG...]]...
```

Build, then try two independent jobs using your own executable paths:

```sh
yavo build examples/process-batch/main.yv --release -o process-batch
./process-batch -j 2 --timeout-ms 5000 --limit-bytes 4096 -- \
  ./check-format "source one.yv" ::: ./check-format source-two.yv
```

For a runnable example using **only the bundled test fixture**, run this
Python snippet from the repository root after building:

```python
import subprocess, sys
fixture = [sys.executable, "-I", "-X", "utf8", "examples/process-batch/fixture.py"]
p = subprocess.run(["./process-batch", "-j", "2", "--limit-bytes", "8", "--",
                    *fixture, "argv", "$X", ":::",
                    *fixture, "streams", "12", "2", "7"])
assert p.returncode == 1
```

The first child's stdout contains the literal `["$X"]`; the second reports
`code: 7`, `stdout: "oooooooo"`, `stdout_truncated: true`, `stderr: "ee"`.

## Arguments and limits

* The options precede the required `--`. Each may appear once. Use unsigned
  decimal digits; `--help` or `-h` alone prints help. The entire command list
  is checked for empty programs and malformed separators before dispatch.
* After `--`, every token is passed as-is, including empty arguments, option
  names, whitespace, and metacharacters. Only the exact token `:::` is
  reserved. Use `procbatch.runWindow` directly for an argument equal to
  `:::`. There is no command-string parser, implicit shell or PATH lookup.
  Use explicit executable paths; Windows requires a path with a directory
  separator and an `.exe` suffix. Your invoking shell can still expand
  unquoted tokens before this CLI starts. An interpreter **explicitly**
  chosen as PROGRAM can interpret its arguments. This is not a sandbox.
* Children run in the current directory, with stdin from the null device
  and an empty environment except for SYSTEMROOT on Windows. Use trusted
  programs. Keep the batch within the host's command-line size limit.
* Jobs: **1** by default, 1–16. Each window starts at most N children,
  drains both pipes while they run, joins every child, and reports before
  the next window starts. This is a barrier, not a sliding worker pool.
* Timeout: **30000 ms** per child, range 1–2147483647. Timeout cancels the
  managed process group / Windows job and waits for the direct child. The
  limit is not a bound on total batch time or on writing results. Children
  that deliberately escape a process group are outside its cleanup scope.
* Limit: **65536 bytes** retained per child **per stream**. Jobs × limit
  must not exceed 8388608. A zero limit discards all output; both pipes
  continue to drain after the cap. At most 16 MiB of raw prefixes per
  window, not a process RSS cap: argv, pipe buffers and temporary JSON
  encoding (up to six output bytes per input byte) need additional memory.

## Results

`index` starts at 1; arguments are not echoed. `code` is the normal exit
status or -1; `signal` is a POSIX terminating signal or 0. `timed_out` and
`elapsed_ms` describe the run. `error` is null for a completed run (even
nonzero, signalled or timed out), otherwise `launch`, `argument`, `utf8`,
`supervision` or `worker`. `detail` carries the OS error or UTF-8 offset
when available. Check error and timeout before interpreting the exit code.

`stdout` and `stderr` are independent UTF-8 JSON strings, or
`{"hex":"ff00"}` for a prefix that is not valid UTF-8, including a cut
inside a multibyte character. `stdout_truncated` and `stderr_truncated`
report discarded bytes independently. No inter-stream timing is implied.

* **0**: all jobs successful. Truncation alone is not a job failure.
* **1**: at least one launch, supervision, exit, signal or timeout failure.
  Other jobs still run; each outcome stays in its assigned position.
* **2**: usage, invalid window or output failure. Diagnostics go to stderr.
  A failed write can leave a partial last row; no next window starts.

## Verification

```sh
yavo check examples/process-batch/main.yv
yavo build examples/process-batch/main.yv -o process-batch-debug
python3 -B examples/process-batch/check.py ./process-batch-debug
python3 -B examples/process-batch/check.py ./process-batch

# Linux, matching runtime and a host that permits LeakSanitizer
yavo emit-c examples/process-batch/main.yv -o process-batch.c
gcc -std=c17 -pthread -O1 -g -fno-omit-frame-pointer -fno-pie -no-pie \
  -fsanitize=address,undefined -DYV_ALLOC_CHECK -Icompiler/runtime \
  process-batch.c -o process-batch-san
YAVO_ALLOC_CHECK=1 ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  python3 -B examples/process-batch/check.py ./process-batch-san
```

Checks include a two-child rendezvous, ordered output, simultaneous writes
larger than 2 MiB per stream, exact-cap and over-cap cases, binary data,
nonzero exit, missing program, and timeout with retained partial output.
POSIX also checks signal exit, absence of both normal and timed-out child
PIDs **while the runner is still alive**, and a broken output pipe.

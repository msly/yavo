# Bounded subprocess windows

`std/procbatch` is experimental. Its only execution path is
`process.runCapture`. Submit one window of up to 16 commands at a time.
The window size **is** the maximum concurrency. One command runs directly;
larger windows use scoped workers, each with a reserved one-result channel.
Joining before consuming cannot block a sender. No background tasks or
process handles are returned to the caller.

```yv
use std/procbatch

fn run(executable: str, env: []String) -> int {
    let jobs = [BatchCommand{program: executable.toString(),
                             args: ["nonzero".toString()]}]
    let rows = procbatch.runWindow(jobs, env, 5000, 65536) catch _ { return 2 }
    let row = rows[0]
    if row.failure != 0 || row.timedOut || row.signal != 0 { return 2 }
    return row.code
}
```

Pass explicit executable paths (including a directory and `.exe` on Windows),
without argv[0] in `args`. No shell, PATH
search or inherited environment. The environment argument is the complete
list of `NAME=VALUE` entries shared by all commands. Stdin is the null device.
Use the returned rows in input order, **then drop them** before submitting
the next window. A slow command delays the next window; this is not a
work-stealing pool. No job is retried.

* Window size 0 through 16, timeout 1 through 2147483647 ms per child,
  and nonnegative byte limit per pipe. Limit and window size times limit
  must each be at most 8388608. Invalid parameters give `InvalidWindow`,
  `InvalidTimeout` or `InvalidLimit` **before launch**. Empty windows with
  valid limits succeed with zero rows.
* At most 16 MiB of captured payload per window, not a total RSS bound.
  Read the raw `stdout` and `stderr` prefixes and independent
  `outTruncated` / `errTruncated` flags. A zero limit discards bytes but
  still drains both pipes. A prefix need not end on a UTF-8 boundary.
* `failure == 0` means a child status was collected, **not** exit zero.
  Check `timedOut`, then `signal`, then `code`; see also `elapsedMs`.
  A timeout/cancellation is confined to the OS process group or job;
  this is not a sandbox for untrusted executables.
* Other failures are per slot and have `code == -1`: 1 launch/setup
  (`detail` OS code), 2 invalid argument, 3 invalid UTF-8 (`detail` offset),
  4 supervision/drain/reap (`detail` OS code), 5 missing worker reply.
  None of these drops the following results.

## Reproduce on Linux

From a checkout **integrating the matching compiler, runtime and std**,
use a fresh output directory and the locked Zig toolchain.

```sh
set -eu
D=experiments/yv-d4-procbatch
B=$(mktemp -d)
C=$(command -v yavo)
cc -std=c11 -Wall -Wextra -Werror "$D/fixture.c" -o "$B/fixture"
"$C" check "$D/probe.yv"
"$C" build "$D/probe.yv" -o "$B/debug"
"$C" build "$D/probe.yv" --release -o "$B/release"
"$C" emit-c "$D/probe.yv" -o "$B/probe.c"
cc -std=gnu11 -O2 -DYV_ALLOC_CHECK -Icompiler/runtime "$B/probe.c" -pthread -lm -o "$B/alloc"
cc -std=gnu11 -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined \
   -fno-sanitize-recover=all -no-pie -Icompiler/runtime "$B/probe.c" -pthread -lm -o "$B/san"
ASAN_OPTIONS=detect_leaks=0:abort_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
    python3 "$D/check.py" --compiler "$C" "$B/fixture" "$B/debug" "$B/release" "$B/alloc" "$B/san"
```

The fixture is local and writes markers only in an empty temporary working
directory. No existing programs are passed to the batch API. The test checks:

* six negative compile cases and preflight rejection without side effects;
* literal shell metacharacters, empty/quoted arguments, explicit environment,
  null stdin, binary NUL/0xff bytes, exact, one-over and zero-byte limits;
* a 16-way startup barrier, ordered results, timeout with prefix retention,
  missing executable, invalid argv and exit 7 in the same window;
* eight two-command windows, each child writing 1 MiB to each pipe,
  retaining exactly 4097 bytes from each with both truncation flags;
* before the parent exits, Linux descriptor counts match and all 17 recorded
  child PIDs, including the timeout, have disappeared from procfs.

The allocation-count build is separate from ASan/UBSan. This environment
blocks LeakSanitizer thread attachment even for an empty C main (EPERM).
Enable `detect_leaks=1` on a host that permits it.

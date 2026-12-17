# Linux loopback cross-check

The Python fixture only uses IPv4 127.0.0.1. Each side creates its own
ephemeral listener. There is no configurable remote endpoint, name lookup,
external HTTP stack, proxy, TLS, or long-running service. The first 17
cases send data via stdin to the local head parser only.

The transport test uses **one** Yavo process for both roles. Python first
acts as the independent server, checking GET bytes and supplying bounded
responses. It then acts as an independent client, checking status, fields,
body and connection closure. It checks the live child's descriptor count
via /proc after each operation, not just on process exit.

* 75 client exchanges and 70 service exchanges, including 32 pairs of
  short-EOF then success in each direction. Each request is a fresh
  connection. The service keeps one listener until explicitly closed.
* 148 descriptor checkpoints: 75 + 70, listener creation and close, and
  one timed-out accept with no incoming connection. Only an active listener
  may add one descriptor above baseline. This checks descriptor recovery,
  not retained allocator arenas or kernel TIME_WAIT sockets.
* Distinct writes split the terminator and a UTF-8 code point. Another
  case verifies the absolute byte offset of a truncated UTF-8 sequence
  with the correct Content-Length. The fixture checks all 1 MiB at the
  body limit, rejects a declared 1 MiB + 1 before sending a payload,
  and checks 8192 vs. 8193 byte heads in both directions. Only an
  oversized head may cause reset instead of EOF (unread input).
* Both parked peers and peers making progress exercise the 200 ms budget.
  The latter write roughly every 60 ms, faster than an idle timeout but
  too slow to complete the whole message in budget. Valid exchanges must
  finish without waiting for the fixture to hang up. TCP may coalesce
  writes: these are segmented sends, not an assertion about packet counts.

Run against a D5 compiler with the matching standard library and runtime.
Use the preinstalled toolchain for Debug and Release. No network install
or CI step is required.

```sh
set -eu
C=$(command -v yavo)
D=experiments/yv-d5-http-verify
B=$(mktemp -d)
"$C" check "$D/probe.yv"
"$C" build "$D/probe.yv" -o "$B/debug"
"$C" build "$D/probe.yv" --release -o "$B/release"
"$C" emit-c "$D/probe.yv" -o "$B/probe.c"
cc -std=gnu11 -O1 -g -fno-omit-frame-pointer -no-pie -DYV_ALLOC_CHECK \
  -Icompiler/runtime -fsanitize=address,undefined -fno-sanitize-recover=all \
  "$B/probe.c" -pthread -lm -o "$B/san"
ASAN_OPTIONS=detect_leaks=0:abort_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  python3 "$D/check.py" "$B/debug" "$B/release" "$B/san"
```

The instrumented build counts live Yavo blocks and runs ASan/UBSan;
LeakSanitizer is disabled in this invocation. Python must run without -O.

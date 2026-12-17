# POST transport checks (Linux)

From the checkout root, use the D19 compiler and an existing private output
directory with space for one probe. Skip the build if it is already available.

```sh
"$YAVO" build experiments/yv-d19-http/verify/probe.yv -o "$OUT/d19-probe" --release
python3 -B experiments/yv-d19-http/verify/check.py "$OUT/d19-probe"
```

The script reuses D5's local test helpers. It takes no host or port argument.
Malformed and unsupported header cases run in memory. Each side of the
transport talks only to the other fixture on a fresh 127.0.0.1 port.
Length and error offsets count bytes. A normal peer keeps its write half
open, so a reader cannot rely on EOF for framing. Timed fragments arrive
every 60 ms but collectively exceed the 200 ms deadline. Repeated early EOF
and success pairs test cleanup **before** process exit: each checkpoint
requires the original descriptor count plus exactly one while listening.
Client/server totals include local limit rejections without a connection.

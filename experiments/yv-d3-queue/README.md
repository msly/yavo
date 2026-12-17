# Ordered queue regression

From the repository root, with a D3 compiler:

```sh
mkdir -p build/d3-queue
yavo build examples/yv-search/main.yv --release -o build/d3-queue/yv-search
python3 experiments/yv-d3-queue/check.py build/d3-queue/yv-search
```

The script runs real subprocesses with a 30-second timeout each, not a
simulation of the queue. It compares stdout, stderr and process status to
independently built expectations at 1, 2, 4, and 16 jobs. It creates 37 files
in reverse order, with a slow miss first and 10,836 matching lines behind it,
then inserts malformed files and a newline-bearing path (POSIX). A closed
pipe (POSIX) and /dev/full (where available) test cancellation under load.

At 1 job the coordinator calls the scanner directly and writes synchronously.
At N > 1 it spawns N scoped workers. The input FIFO and the pending ring
each have a limit N, **not** two independent windows: every queued or
executing file is represented by one pending slot. The coordinator may hold
one extra walk entry before retiring the oldest slot. Each slot can buffer
one row and one completion code. There can additionally be one row being
produced or blocked in send per worker and one being written, plus the
scanner's own bounded line and chunk buffers. This is not a fixed RSS
guarantee: row length, worker count and traversal depth matter.

Workers never await the coordinator's verdict. A worker closes its own rows
then sends its code once, into a dedicated single-slot channel. The oldest
job cannot be starved by later jobs filling their own channels: work is FIFO,
and the coordinator drains in that same order. On a write failure, the
coordinator closes **all** outstanding row channels before leaving the
thread scope, waking blocked senders. This does not forcibly interrupt a
file read or a scan that has not reached a send; those can run to EOF.

# sync01: bounded receives on an existing channel

`use std/sync` keeps the built-in synchronization types and adds one
ordinary generic Yavo function:

```text
sync.recvBatch[T](ch: Channel[T], limit: int) -> Vec[T]
```

The function borrows the channel handle and returns an owned vector.
Use an explicit payload type. The existing Channel restrictions still
apply: T must be Send and must not borrow data. Each successful receive
transfers one value, in receive order. No cloning or automatic close.

* A nonpositive limit returns an empty vector **without receiving**.
* A positive limit waits for that many messages or a closed, drained
  channel. Buffered values survive close. An empty batch with a positive
  limit means the channel was closed and drained.
* A batch is a sequence of individual receives, not an atomic reservation.
  Other receivers can interleave. Individual producers retain their FIFO
  order; the interleaving of producers is unspecified.
* The vector grows with received messages, not by reserving the limit.
  This bounds message count, not bytes. On an open channel a short batch
  waits for more sends or close, possibly forever. It is not a poll.
  When producing in the same thread, avoid filling a channel past capacity
  or waiting for messages that cannot arrive.

```yv
use std/sync

fn main() {
    let ch = Channel[int]{cap: 2}
    ch.send(12) catch _ { return }
    ch.send(30) catch _ { return }
    ch.close()
    let values = sync.recvBatch[int](ch, 3)
    println(values[0] + values[1])
    println(sync.recvBatch[int](ch, 3).len())
}
```

Output: `42`, then `0`. Given the same `ch`, `sync.recvBatch[int](ch, true)`
and `sync.recvBatch[String](ch, 1)` both fail type checking (E0001).
A moved handle is rejected with E0402, a borrowed payload with E0704
and a non-Send payload such as `Rc[int]` with E0701.

```sh
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/sync01/check.py build/seed/yavo
# Linux, also instrument the emitted C:
python3 -B experiments/abstractions-2026-12-14/sync01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`. The gate tests open
channel limits, close/drain, ownership after the channel is dropped,
an optional payload distinct from end-of-stream, a capacity-one channel
with 4,099 owned strings, and two concurrent producers sending 4,096
integers in total. It does not assert scheduler fairness or use sleeps.
ASan and UBSan check memory safety and undefined behavior, not data races.

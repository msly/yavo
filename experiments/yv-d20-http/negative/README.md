# D20: HTTP ownership, compile-only checks

From the project root, use the **D20 compiler with its embedded std/http**:

```sh
python3 experiments/yv-d20-http/negative/check.py /absolute/path/to/yavo
```

The runner writes one temporary source at a time under the working directory.
It only invokes `check --json`, never a compiler build or a test service.
The 5 accepted and 39 rejected cases pin the exit status, source hash,
diagnostic count, file, line and code. A missing API or unrelated error is
not an acceptable rejection.

## What the checks mean

* A listener and a connection are distinct move-only owners. An owner can
  move; a caller cannot keep using the old binding, return a borrowed copy,
  duplicate its box in a vector clone, or pass overlapping mutable borrows.
* A non-exported concrete record alone would not hide its fields. Here the
  public field is an **erased box** with a non-exported, nominal interface.
  Callers cannot name the actual implementation or substitute an integer,
  structural lookalike or a local interface of the same name.
* There is **no field privacy**. The positive `projection` case calls the
  same safe operations directly through `.state`. A caller can also swap
  states of two connections; this transfers, not duplicates, the resources.
  Do not swap only their states: the separately mutable target, method and
  body would no longer describe the peer. Move or swap whole values.
* A response consumes the live connection at run time, not its binding at
  compile time. Cleanup and repeated-use errors need runtime tests. Legacy
  integer handles still work and are not protected by these typed APIs.

# Reader / Writer without a new language feature

Run from the repository root with the installed Yavo compiler and its pinned Zig:

```sh
yavo run examples/interface-copy/main.yv
python3 -B examples/interface-copy/check.py --compiler build/seed/yavo
```

For the second command, pass the path to the compiler you want to test. The
Python harness is for acceptance only; the two Yavo modules have no dependencies
outside this directory.

[transfer.yv](transfer.yv) exports two nominal interfaces and one ordinary generic
`copy[R: Reader, W: Writer]`. It uses one writable byte rather than assuming
a writable `[]byte` slice. Readers return true with a byte, false on EOF, or a
read error. Writers accept that byte, reject it with a write error, or report
no progress (converted to `.NoProgress`, not retried). Errors propagate via
`try`; bytes consumed before a write failure are not rolled back.

[main.yv](main.yv) passes two different reader types to that same function.
The output shows the result, final reader cursor or repetitions left, and the
writer's accepted count; the last field, when present, is the byte sum.

```text
message 4 4 4 415
repeat 3 0 3 264
eof 0 0 0
read -1 2 2 186
write -2 2 1 89
stall -3 1 0
```

The negative control [reject_missing_reader.yv](reject_missing_reader.yv)
has the right method signature but omits the explicit Reader declaration;
it must fail with E0001. [check.py](check.py) also checks exact Debug and Release
output, the allocation report on the concrete `main` caller (`no_alloc`,
no opaque calls), and two specialized copy loops in emitted C with direct
calls to distinct readers and a shared writer. The C check tracks the current
backend's naming and loop shape, not a stable C ABI. Unused dynamic-interface
helpers may still appear outside these functions. This is not a general
allocator audit, a throughput benchmark or an OS file/socket implementation.

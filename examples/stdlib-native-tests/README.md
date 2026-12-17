# Standard library native tests

Each `*_test.yv` has a normal `fn main()`. A failed assertion, unexpected
success or unexpected error must fail the program. No annotations or test
library are required.

* `csv_header_test.yv` is the unchanged D45 native header probe. It checks
  duplicate decoded names at the original byte offset, unready or
  mismatched parser state, and the ability to continue parsing after a
  rejected header. The original CSV test remains in its own suite.
* `strings_split_once_test.yv` is the unchanged D46 native split probe.
  It distinguishes missing from present-empty suffixes, covers repeated
  multibyte delimiters, and mutates the separator while both returned
  views are live. The original string test remains in its own suite.
* `fs_test.yv` adapts the bounded-read01 probe. It reads its own UTF-8 source
  from the project directory, checks the exact byte limit, and requires
  `TooLarge` one byte below it and `InvalidLimit` for a negative limit.
* `json_test.yv` adapts the D9 JSON reuse probe. It checks duplicate escaped
  keys, missing fields, a syntax error at byte 14 in an unselected field,
  and reuse of the same result slots after the error.

* `utf8_take_test.yv` adapts the D49 ownership probe. It checks source
  clearing and reuse, unchanged rejected bytes and first-error offsets,
  then truncates a malformed or incomplete suffix and takes the valid
  prefix on retry. This checks observable state, not pointer identity.
* `input_utf8_test.yv` reads the checked-in `input-utf8.txt` (no final LF).
  Four-byte raw blocks force the decoder to return `ABC`, keep the
  incomplete scalar, then return `éZ`. EOF, close and ownership of the
  previously returned text are checked.

Use an **absolute** path in `YAVO`, with the compiler's configured Zig
toolchain. The new cases require a compiler with `String.tryTakeUtf8`
(D50 or later). POSIX commands from the repository root:

```sh
cd examples/stdlib-native-tests
"$YAVO" test --json
python3 -B check_diagnostics.py "$YAVO"
```

Native discovery should pass six programs, in filename order:
`csv_header_test.yv`, `fs_test.yv`, `input_utf8_test.yv`, `json_test.yv`,
`strings_split_once_test.yv`, `utf8_take_test.yv`. To select only the CSV
and split tests (result order is still by filename):

```sh
"$YAVO" test --json -- strings_split_once_test.yv csv_header_test.yv
```

To run in a clean project, copy the test directory, including
`input-utf8.txt`. The tests do not write any input files.

The second command uses the exact D49 active-view fixture. It requires
exit 1 and E0102 on the mutable borrow at line 4, column 32. The fixture
has no `_test.yv` suffix because the native runner must not count a
compiler failure as a passing runtime test.

Neither command is invoked by the current Linux Full workflow; run both
explicitly. The small file test forces a raw block boundary, not a
producer pause. Pause/short-read fault injection, buffer identity and
sanitizer experiments remain separately exercised by the D50 gates.

## Optional failure probes

In that temporary project, create the following files **without** the
`_test.yv` suffix. They are explicit-only and not part of the passing suite.
Run each command separately: all must exit nonzero for different reasons.

| File | Complete source | Command | Expected evidence |
| --- | --- | --- | --- |
| `compile.yv` | `fn main() { let x: int = false }` | `"$YAVO" test compile.yv` | Compiler diagnostic E0001 |
| `run.yv` | `fn main() { panic("intentional failure") }` | `"$YAVO" test run.yv` | Runtime panic with the message |
| `timeout.yv` | `fn main() { loop {} }` | `"$YAVO" test --timeout-ms 100 -- timeout.yv` | Runtime timeout, not a compile error |

# Project CSV: borrowed Result composition

This independent, project-root-relative fixture reduces a common table operation
to checking the bounds of a cell window and deriving information from the
borrowed window. The data is a vector of owning `String` values, like the
decoded fields in the streaming CSV example. The generic producer and consumer
are ordinary user functions. The script stages the real lookup producer from
`../lib/views.yv` and fixture consumers from `lib/stats.yv` into one project. `checked` returns a borrowed
slice with an explicit `of items` source or a `CsvError`; the test does not
copy cells or widen lifetimes.

`tagged` combines a fallible `&T` producer with a two-parameter consumer.
The visible tag field establishes one type; the inline `try` supplies the other.
The result remains borrowed when dereferenced for `len()`. Adjacent cases
require the first invalid argument to win and reject mutation of the live owner.

```sh
python3 -B verify.py /absolute/path/to/yavo --receipt /tmp/project-composition.json
python3 -B verify.py /absolute/path/to/baseline-yavo --baseline --receipt /tmp/project-composition-baseline.json
```

The baseline is the previous compiler, before borrowed Result inference was
added. `--baseline` deliberately expects the inline generic-inference rejection
and records where it masks a concrete nested error. It is not a substitute for
running candidate validation. Both modes keep the still-legal temporary and
explicit-type spellings, and both reject mutation of a live borrow and an escape
from a dropped local. The order fixtures check each argument is evaluated once,
left to right, and a propagated error skips the following argument while
dropping the local resource exactly once. Each normal and error return emits
one marker; neither diagnostic priority check depends on a marker.

The script is an explicit regression entry, not an addition to the frozen
Full corpus. It invokes the real front end (plain and JSON), C emission and Zig
build for every case, then executes each successful binary. Negative cases must
create no requested output.

For the review of the inline projection, run the same harness with
`--review-baseline` against the compiler at `a95ec3c`: it expects the
explicit nominal type argument to reproduce E0001, unlike the corrected
compiler. The new coverage compares inferred, local explicit, and imported
qualified cell types; it checks a stored Result and a non-generic producer,
and requires E0102/E0303 directly through the nested `first(try ...)` call.
The order fixtures emit distinct markers for success (9) and error (10).

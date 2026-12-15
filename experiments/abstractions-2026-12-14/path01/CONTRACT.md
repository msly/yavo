# path01: lexical slash-delimited paths

This experiment adds three borrowed views, implemented in ordinary Yavo and
imported with `use std/path`. There is no filesystem access, allocation of
result strings, or platform-specific path parser.

```text
baseName(p: str) -> str of p
parent(p: str) -> str of p
extension(p: str) -> str of p
```

The only separator is ASCII `/`, on all three hosts. A backslash or colon is
ordinary text. The module is for logical slash-delimited paths, not for
interpreting native Windows drives, UNC paths, or device paths. The helpers
do not normalize `.` or `..`, resolve symlinks, validate filesystem names,
or authorize filesystem access. In particular they do not prevent traversal.

All three ignore trailing separators before inspecting the final component.
`baseName` returns an empty view for empty or all-slash input. `parent`
drops the final component and its preceding run of separators; it preserves
an initial root as a single slash if no other parent remains, and returns a
single slash for all-slash input. Otherwise it preserves bytes before the
removed separator run, including internal repeated slashes. A bare relative
name and empty input have an empty parent. `extension` returns just the bytes
after the final dot in the basename. It returns empty for no dot, a sole
leading dot, or a final dot, including the basenames `.` and `..`.

| Input | baseName | parent | extension |
| --- | --- | --- | --- |
| `src//工具/读我.yv///` | `读我.yv` | `src//工具` | `yv` |
| `archive.tar.gz` | `archive.tar.gz` | empty | `gz` |
| `/a///` | `a` | `/` | empty |
| `////` | empty | `/` | empty |
| `a/../.config` | `.config` | `a/..` | empty |
| `name.` | `name.` | empty | empty |
| `C:foo\bar` | `C:foo\bar` | empty | empty |
| empty | empty | empty | empty |

Returned `str` values borrow the corresponding input: they may not outlive
its owner, and an API forwarding one must correctly declare its borrow origin.
Wrong argument types and unexported names are compile errors, not fallback
path conversions. Results are lexical and do not imply that a path exists.

For example:

```yv
use std/path

fn main() {
    let p = "src/工具/读我.yv/"
    let name = path.baseName(p)
    let dir = path.parent(p)
    let ext = path.extension(p)
    println("${name}|${dir}|${ext}")
}
```

Output: `读我.yv|src/工具|yv`. Keep the input name distinct from
`path`; local bindings can shadow a module name.

## Reproduce

From the repository root on the experimental branch:

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/path01/check.py build/seed/yavo
# Linux with GCC; also run AddressSanitizer and UndefinedBehaviorSanitizer:
python3 -B experiments/abstractions-2026-12-14/path01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`. The experimental standard
library workflow runs the Debug/Release and compile-reject cases on Linux
x86_64, Windows x86_64 and macOS arm64, with sanitizers on Linux. It also
keeps the existing standard imports, bounded reads, migration CLI, bootstrap
fixed point and frozen regression corpus in the matrix.

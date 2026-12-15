# strings01: strip one literal affix

These are ordinary Yavo functions imported with `use std/strings`. They
combine the existing `startsWith` / `endsWith` test and slice into a single
operation, preserving the distinction between no match and an empty result.

```text
stripPrefix(text: str, prefix: str) -> ?str of text
stripSuffix(text: str, suffix: str) -> ?str of text
```

Matching is exact, case-sensitive UTF-8 byte equality at the requested end.
One matching prefix or suffix is removed, not all repeated copies. An empty
affix always matches; a nonempty affix cannot match an empty string. An
affix equal to the whole input returns `some("")`; a miss returns `none`.
No normalization, case folding, grapheme segmentation, or regex is performed.

The result borrows only `text`, not the affix. It is a view of a UTF-8
boundary-aligned slice, not an allocated result string. Keep its owner
alive and do not mutate it before the last use of the view; use
`.toString()` when a separate owned result is needed. A matched affix can
go out of scope without invalidating a view of the input.

| Call | Result |
| --- | --- |
| `stripPrefix("abab", "ab")` | `some("ab")` |
| `stripSuffix("文档.yv", ".yv")` | `some("文档")` |
| `stripPrefix("雪", "雪")` | `some("")` |
| `stripSuffix("", "")` | `some("")` |
| `stripPrefix("x", "")` | `some("x")` |
| `stripPrefix("Name", "name")` | `none` |
| `stripSuffix("", ".yv")` | `none` |

```yv
use std/strings

fn main() {
    let stem = strings.stripSuffix("文档.yv", ".yv") ?? "not a Yavo source"
    let tag = strings.stripPrefix("tag:tag:OK", "tag:") ?? "missing tag"
    println("${stem}|${tag}")
}
```

Output: `文档|tag:OK`. The compile-reject fixtures cover incorrect input
types and uses of borrowed results that would outlive or conflict with the
original input.

## Reproduce

```sh
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py build --require-current --output build/seed
python3 -B experiments/abstractions-2026-12-14/strings01/check.py build/seed/yavo
# Linux, additionally exercise the generated C under ASan/UBSan:
python3 -B experiments/abstractions-2026-12-14/strings01/check.py build/seed/yavo --sanitize-cc gcc
```

On Windows use `python` and `build/seed/yavo.exe`. The experimental workflow
also retains the previous std import, migration CLI, bounded reads, lexical
paths, fixed point and frozen regression checks.

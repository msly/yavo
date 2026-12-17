# Physical-line layout guard tests

Stage the actual compiler modules in a fresh directory. From the repository
root, set `YAVO` to a native compiler (D10 or later). No input is overwritten.

```sh
set -eu
d=$(mktemp -d)
cp selfhost/lexer.yv selfhost/support.yv selfhost/digest.yv selfhost/fmt_lex.yv \
    selfhost/fmt_layout.yv experiments/yv-d11-fmt/layout/main.yv "$d/"
"$YAVO" check "$d/main.yv"
"$YAVO" emit-c "$d/main.yv" -o "$d/main.c"
cc -std=gnu11 -O2 -Icompiler/runtime "$d/main.c" -pthread -lm -o "$d/test"
"$d/test"
# Linux ASan + UBSan (LSan is unavailable under ptrace).
cc -std=gnu11 -O1 -g -fno-omit-frame-pointer -no-pie -DYV_ALLOC_CHECK \
    -Icompiler/runtime -fsanitize=address,undefined -fno-sanitize-recover=all \
    "$d/main.c" -pthread -lm -o "$d/test-san"
ASAN_OPTIONS=detect_leaks=0 "$d/test-san"
```

Expect `layout: 25 exact/idempotent, 6 rejected` from both runs. These are
layout-unit assertions, not parser acceptance: fragments intentionally include
ambiguous syntax, a depth-256 boundary case and malformed delimiters. Each
success checks exact bytes, an unchanged token/trivia stream on each pass and
a fixed point after one pass. Rejections also exercise an invalid source range,
the 257th open delimiter and indentation expansion past 16 MiB. The CLI parses
first and may reject invalid or deeply nested input earlier.

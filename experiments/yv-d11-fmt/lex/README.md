# fmt lexer guard tests

From the repository root with `YAVO` pointing to a bootstrapped native
compiler (D10 or newer), run in a fresh staging directory. No user source is
formatted in place. The test imports the production lexer and guard directly
and does not require the CLI formatter or layout pass.

```sh
set -eu
d=$(mktemp -d)
cp selfhost/lexer.yv selfhost/support.yv selfhost/digest.yv selfhost/fmt_lex.yv \
    experiments/yv-d11-fmt/lex/main.yv "$d/"
"$YAVO" check "$d/main.yv"
"$YAVO" emit-c "$d/main.yv" -o "$d/main.c"
cc -std=gnu11 -O2 -Icompiler/runtime "$d/main.c" -pthread -lm -o "$d/test"
"$d/test"
# Linux ASan + UBSan
cc -std=gnu11 -O1 -g -fno-omit-frame-pointer -no-pie -DYV_ALLOC_CHECK \
    -Icompiler/runtime -fsanitize=address,undefined -fno-sanitize-recover=all \
    "$d/main.c" -pthread -lm -o "$d/test-san"
ASAN_OPTIONS=detect_leaks=0 "$d/test-san"
```

The corpus distinguishes physical and synthetic newlines, checks exact comment
and literal bytes (including NUL, UTF-8, nesting and spelling), and exercises
parser-sensitive adjacency. Adversarial scan inputs include deliberately
mismatched source/token vectors to catch unsafe gaps and scalar boundaries.

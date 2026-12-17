#!/bin/bash
set -euo pipefail
: "${YAVO:=../../evidence/fast/yavo}"
: "${YAVO_RUNTIME:=../../integration/compiler/runtime}"
printf 'key\nbuffered\nlast' > good.csv
printf 'key\nx"' > quote.csv
printf 'key\nx\377' > utf8.csv
printf 'key\nx\r' > end.csv
"$YAVO" check main.yv
out=$(mktemp -d ./build.XXXXXXXX)
"$YAVO" emit-c main.yv -o "$out"/test.c
cc -O0 -pthread -I "$YAVO_RUNTIME" "$out"/test.c -o "$out"/test -lm
sha256sum "$YAVO" "$YAVO_RUNTIME/yavo_rt.h" main.yv *.csv "$out"/test.c "$out"/test
ulimit -n 10
printf 'soft fd limit: %s\n' "$(ulimit -n)"
"$out"/test

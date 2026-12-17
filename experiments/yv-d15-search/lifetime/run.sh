#!/bin/sh
# run.sh REPO ABS_YAVO ABS_BUILD [read|readBlock]
set -eu
src=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$1" && pwd)
yavo=$2
mkdir "$3"
out=$(cd "$3" && pwd)
cd "$src"
method=${4:-read}
unset TEST_INPUT_BLOCK
case $method in
    read) ;;
    readBlock) export TEST_INPUT_BLOCK=1 ;;
    *) exit 2 ;;
esac
echo "method=$method"
sha256sum "$yavo" | cut -d' ' -f1
export YAVO_ALLOC_CHECK=1
export ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1

reject() {
    code=0
    "$yavo" check "$1" --json >"$out/$2.json" || code=$?
    test "$code" = 1
    python3 -B - "$out/$2.json" "$2" "$3" "$4" <<'PY'
import json, sys
path, name, expected, line = sys.argv[1:]
diag, = json.load(open(path))["diagnostics"]
if (diag["code"], diag["line"]) != (expected, int(line)):
    raise ValueError(diag)
print(name, diag["code"], diag["line"], diag["message"])
PY
}
reject reject-sink.yv sink E0402 8
reject reject-thread.yv thread U0001 8
reject reject-vector.yv vector U0001 6
reject reject-nested.yv nested E0010 8
reject reject-optional.yv optional U0001 5
reject reject-alias.yv alias E0102 10
reject reject-borrow.yv borrow E0401 4
reject "$root/experiments/yv-d14-stream/runtime/reject-input-move.yv" move E0402 6
reject "$root/experiments/yv-d14-stream/runtime/reject-input-clone.yv" clone E0010 4

sanitize() {
    cc -std=c17 -fno-strict-aliasing -DYV_ALLOC_CHECK -g -O1 -fno-pie -no-pie \
       -fsanitize=address,undefined -fno-omit-frame-pointer -I "$root/compiler/runtime" \
       -pthread "$@" -lm
}
# Render the same two programs into a fresh, isolated project. Replace
# only the API name, never the raw read, expectations or input bytes.
cp a.txt b.txt c.txt d.txt "$out/"
for app in input_test failures; do
    sed "s/input\.read(/input.$method(/g" "$app.yv" > "$out/$app.yv"
done
cd "$out"
for app in input_test failures; do
    "$yavo" emit-c "$app.yv" -o "$out/$app.c"
    sanitize "$out/$app.c" -o "$out/$app-san"
done
sanitize "$out/failures.c" "$src/inject.c" -Wl,--wrap=read,--wrap=close -o "$out/wrapped-san"
python3 -B "$src/observe.py" "$out" san
"$yavo" test --json input_test.yv
for app in input_test failures; do
    "$yavo" build "$app.yv" --release -o "$out/$app-release"
done
python3 -B "$src/observe.py" "$out" release

#!/bin/sh
# Usage: sh run-owner-text.sh <Yavo checkout root> <writable output dir> <path to yavo>
set -eu
src=$(dirname "$0")
inc=$1/compiler/runtime
out=$2
yavo=$3
mkdir -p "$out"
"$yavo" emit-c "$src/input-text-probe.yv" -o "$out/input-text.c"
cc -std=c17 -O1 -g -DYV_ALLOC_CHECK -pthread -I"$inc" -fno-omit-frame-pointer \
  -fsanitize=address,undefined -no-pie "$out/input-text.c" -lm -o "$out/input-text"
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  python3 "$src/input-text-crosscheck.py" "$out/input-text"
for what in move clone; do
  if "$yavo" check "$src/reject-input-$what.yv" >"$out/reject-$what.log" 2>&1; then
    echo "unexpected pass: $what" >&2
    exit 1
  fi
  case $what in
    move) grep 'E0402:' "$out/reject-$what.log" ;;
    clone) grep 'E0010:' "$out/reject-$what.log" ;;
  esac
done

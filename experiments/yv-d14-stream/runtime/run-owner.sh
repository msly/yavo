#!/bin/sh
# Usage: sh run-owner.sh <Yavo checkout root> <writable probe output dir>
set -eu
src=$(dirname "$0")/input-owner-probe.c
inc=$1/compiler/runtime
out=$2
mkdir -p "$out"
cc -std=c17 -Wall -Wextra -Wno-unused-function -Wno-unused-variable -O1 -g \
    -fno-omit-frame-pointer -I"$inc" -pthread -fsanitize=address,undefined -no-pie \
    -Wl,--wrap=close "$src" -lm -o "$out/input-owner-probe"
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
    timeout 15s "$out/input-owner-probe"

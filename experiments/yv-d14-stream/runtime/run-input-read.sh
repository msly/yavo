#!/bin/sh
# Usage: sh run-input-read.sh <Yavo checkout root> <writable probe output dir>
set -eux
src=$(dirname "$0")/input-read-probe.c
inc=$1/compiler/runtime
out=$2
mkdir -p "$out"
gcc --version | head -1
sha256sum "$src" "$inc/yavo_rt.h"
gcc -std=c17 -O2 -pthread -I"$inc" -Wl,--wrap=read "$src" -lm -o "$out/input-read-opt"
timeout 10s "$out/input-read-opt"
gcc -std=c17 -O1 -g -pthread -I"$inc" -Wl,--wrap=read \
    -fsanitize=address,undefined -fno-omit-frame-pointer -no-pie "$src" -lm -o "$out/input-read-san"
# ASan/UBSan + runtime allocation counter; LSan not supported under ptrace.
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 timeout 10s "$out/input-read-san"

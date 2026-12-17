#!/bin/bash
# Arguments: built D16 yavo compiler, D16 repository root, empty work area.
set -euo pipefail
yc="$(realpath "${1:?compiler}")"
repo="$(realpath "${2:?repository}")"
mkdir -p "${3:?work area}"
tmp="$(mktemp -d "$(realpath "$3")/yv-tails.XXXXXXXX")"
cd "$(dirname "$0")"
sha256sum public-tails.yv
"$yc" fmt --check public-tails.yv
"$yc" check public-tails.yv --emit-c "$tmp/public-tails.c"
gcc -O1 -g -std=c17 -pthread -fno-strict-aliasing -DYV_ALLOC_CHECK \
    -I "$repo/compiler/runtime" -fsanitize=address,undefined \
    -fno-sanitize-recover=all -fno-omit-frame-pointer -no-pie \
    "$tmp/public-tails.c" -lm -o "$tmp/public-tails"
# LSan cannot enumerate threads under ptrace here. The Yavo runtime
# independently checks live heap block count on normal termination.
ASAN_OPTIONS=detect_leaks=0:quarantine_size_mb=16 \
UBSAN_OPTIONS=halt_on_error=1 "$tmp/public-tails"
echo "ASan + UBSan + YV_ALLOC_CHECK: PASS"

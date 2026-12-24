#!/bin/sh
# Run from repository root with a candidate compiler and a fresh output path.
set -eu
: "${YAVO:?absolute compiler path}" "${OUT:?new output directory}" "${YAVO_HOME:?installed locked Zig}"
mkdir -m 700 "$OUT"; mkdir "$OUT/logs" "$OUT/bin" "$OUT/tmp"
export TMPDIR="$OUT/tmp" TMP="$OUT/tmp" TEMP="$OUT/tmp" PYTHONDONTWRITEBYTECODE=1
export ZIG_LOCAL_CACHE_DIR="${ZIG_LOCAL_CACHE_DIR:-$OUT/local}" ZIG_GLOBAL_CACHE_DIR="${ZIG_GLOBAL_CACHE_DIR:-$OUT/global}"
cd "$(git rev-parse --show-toplevel)"
d=examples/net-resolve
cc -std=c17 -O2 "$d/no_network.c" -o "$OUT/bin/guard"
g="$OUT/bin/guard"
(cd "$d"; "$g" "$YAVO" test --json) >"$OUT/logs/native.jsonl"
"$YAVO" check --json "$d/main.yv" >"$OUT/logs/check.json"
rc=0; "$YAVO" check --json "$d/reject_args.yv" >"$OUT/logs/reject.json" || rc=$?
test "$rc" = 1
python3 -B -c 'import sys,json; ds=json.load(open(sys.argv[1]))["diagnostics"]; assert len(ds)==1 and ds[0]["code"]=="E0102" and ds[0]["primary"]["line"]==8' "$OUT/logs/reject.json"
"$YAVO" build "$d/main.yv" --release -o "$OUT/bin/lookup"
"$YAVO" emit-c "$d/main.yv" -o "$OUT/bin/lookup.c"
"$YAVO" emit-c "$d/resolve_test.yv" -o "$OUT/bin/resolve-test.c"
zig="$YAVO_HOME/toolchains/zig-x86_64-linux-0.17.1/zig"
"$zig" cc -std=c17 -O2 -UNDEBUG -fno-strict-aliasing -DYV_ALLOC_CHECK -DNET05_CLI_FIXTURE -Icompiler/runtime -pthread "$OUT/bin/lookup.c" "$d/audit.c" -Wl,--wrap=getaddrinfo,--wrap=freeaddrinfo -lm -o "$OUT/bin/provider"
(ulimit -n 24; python3 -B "$d/check.py" "$g" "$OUT/bin/lookup" "$OUT/bin/provider") >"$OUT/logs/cli-release.jsonl"
export ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1
for unit in lookup resolve-test provider audit lifetime; do
  set -- "$OUT/bin/$unit.c"
  case $unit in
    provider) set -- "$OUT/bin/lookup.c" "$d/audit.c" -DNET05_CLI_FIXTURE -Wl,--wrap=getaddrinfo,--wrap=freeaddrinfo;;
    audit|lifetime) set -- "$d/$unit.c" -Wl,--wrap=getaddrinfo,--wrap=freeaddrinfo;;
  esac
  cc -std=c17 -O1 -g -fno-strict-aliasing -DYV_ALLOC_CHECK -Icompiler/runtime -pthread -fsanitize=address,undefined -fno-omit-frame-pointer -no-pie "$@" -lm -o "$OUT/bin/$unit-san"
done
(ulimit -n 24; "$g" "$OUT/bin/resolve-test-san") >"$OUT/logs/native-san.txt" 2>&1
(ulimit -n 24; "$g" "$OUT/bin/audit-san") >"$OUT/logs/audit-san.txt" 2>&1
(ulimit -n 24; "$g" "$OUT/bin/lifetime-san") >"$OUT/logs/lifetime.txt" 2>&1
(ulimit -n 24; python3 -B "$d/check.py" "$g" "$OUT/bin/lookup-san" "$OUT/bin/provider-san") >"$OUT/logs/cli-san.jsonl"
# Keep LSan's real exit status separate. Some ptrace-hosted runners cannot run it.
rc=0; (ulimit -n 24; ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 "$g" "$OUT/bin/audit-san") >"$OUT/logs/lsan.txt" 2>&1 || rc=$?
printf '%s\n' "$rc" >"$OUT/logs/lsan.exit"
for target in aarch64-macos x86_64-windows-gnu; do
  "$zig" cc -std=c17 -fno-strict-aliasing -Werror -pthread -target "$target" -Icompiler/runtime -c "$OUT/bin/lookup.c" -o "$OUT/bin/$target.o"
  file "$OUT/bin/$target.o" >"$OUT/logs/$target.txt"
done
printf 'resolve regressions passed; independent LSan exit=%s\n' "$rc"

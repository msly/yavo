#!/bin/sh
# Offline Linux fallback for a checkout without a host Python interpreter.
set -eu
cd "$(dirname "$0")/../.."
root=$(pwd -P)
common=$(git rev-parse --path-format=absolute --git-common-dir)
binary=""
if [ -n "${YAVO_DEV_COMPILER:-}" ]; then
    test -f "$YAVO_DEV_COMPILER" && test -x "$YAVO_DEV_COMPILER" || {
        echo 'YAVO_DEV_COMPILER must be a trusted executable file' >&2
        exit 2
    }
    binary=$(realpath "$YAVO_DEV_COMPILER")
    set -- --compiler "$binary" "$@"
fi
set -- -w "$root" python:3.11-bookworm python3 -B tools/ci/dev.py "$@"
if [ -n "${binary:-}" ]; then
    set -- --mount "type=bind,src=$binary,dst=$binary,readonly" "$@"
fi
exec docker run --rm --network none --pull never --read-only --user "$(id -u):$(id -g)" \
    --mount "type=bind,src=$root,dst=$root,readonly" \
    --mount "type=bind,src=$common,dst=$common,readonly" \
    --tmpfs /tmp:exec,size=256m -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -e GITHUB_REF "$@"

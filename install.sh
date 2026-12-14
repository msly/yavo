#!/bin/sh
# Run this copy from the extracted, verified Yavo release bundle.
set -eu
umask 077
fail() { echo "yavo: $*" >&2; exit 1; }
[ "$#" -eq 0 ] || fail 'usage: sh install.sh (set YAVO_HOME to choose an installation directory)'
cd "$(dirname "$0")"
case "$(uname -s):$(uname -m)" in
    Linux:x86_64) host=x86_64-linux ;;
    Darwin:arm64) host=aarch64-macos ;;
    *) fail 'unsupported host; expected Linux x64 or macOS arm64' ;;
esac
if command -v sha256sum >/dev/null; then sha() { sha256sum <"$1" | awk '{print $1}'; }
elif command -v shasum >/dev/null; then sha() { shasum -a 256 <"$1" | awk '{print $1}'; }
else fail 'need sha256sum or shasum'; fi
for file in yavo install.sh VERSION hello.yv toolchain.lock LICENSE AGENTS.md; do
    [ -f "$file" ] && [ ! -L "$file" ] || fail "missing bundle file: $file"
    want=$(awk -v name="$file" '$2 == name {print $1}' SHA256SUMS)
    [ "${#want}" = 64 ] && [ "$(sha "$file")" = "$want" ] || fail "checksum mismatch: $file"
done
field() { awk -F= -v name="$1" '$1 == name {print $2}' VERSION; }
[ "$(field format)" = yavo-native-1 ] && [ "$(field host)" = "$host" ] || fail 'wrong package architecture'
version=$(field version)
zigversion=$(field zig_version)
[ -n "$zigversion" ] && [ "$zigversion" = "$(awk '$1 == "zig_version" {print $3}' toolchain.lock)" ] || fail 'bad Zig version'
name=zig-$host-$zigversion
url=$(awk -v key="$host" '$1 == key {print $3}' toolchain.lock)
expected=$(awk -v key="$host" '$1 == key {print $4}' toolchain.lock)
[ "$url" = "https://ziglang.org/download/$zigversion/$name.tar.xz" ] && [ "${#expected}" = 64 ] || fail 'invalid toolchain lock'
YAVO_HOME=${YAVO_HOME:-"$HOME/.yavo"}
export YAVO_HOME
case "$YAVO_HOME" in /*) ;; *) fail 'YAVO_HOME must be an absolute path' ;; esac
prefix=$YAVO_HOME
out=$prefix/bin/yavo
tool=$prefix/toolchains/$name
[ ! -e "$out" ] && [ ! -L "$out" ] || fail 'refusing to overwrite yavo; use a new YAVO_HOME'
mkdir -p "$prefix/bin" "$prefix/toolchains"
mkdir "$prefix/.install-lock" || fail 'another install or stale .install-lock'
stage=
cleanup() {
    if [ -n "$stage" ]; then rm -rf "$stage"; fi
    rmdir "$prefix/.install-lock"
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP
stage=$(mktemp -d "$prefix/.install.XXXXXXXX")
cp yavo "$stage/yavo"
chmod 755 "$stage/yavo"
"$stage/yavo" check hello.yv
verify_zig() {
    [ -d "$1/lib" ] && [ -x "$1/zig" ] && [ "$(sha "$1/zig")" = "$(field zig_binary_sha256)" ] &&
        [ "$("$1/zig" version)" = "$zigversion" ] || fail 'invalid Zig installation; use a clean YAVO_HOME'
}
if [ -e "$tool" ] || [ -L "$tool" ]; then
    verify_zig "$tool"
else
    archive=${YAVO_ZIG_ARCHIVE:-}
    if [ -z "$archive" ]; then
        archive=$stage/zig.tar.xz
        curl --fail --show-error --location --proto '=https' --proto-redir '=https' -o "$archive" "$url"
    fi
    [ "$(sha "$archive")" = "$expected" ] || fail 'Zig archive checksum mismatch'
    tar -xJf "$archive" -C "$stage"
    verify_zig "$stage/$name"
    mv "$stage/$name" "$tool"
fi
"$stage/yavo" toolchain status
ln "$stage/yavo" "$out"
printf 'Installed Yavo %s (%s) at %s\nAdd %s/bin to PATH.\n' "$version" "$host" "$out" "$prefix"
if [ "$prefix" != "${HOME:-}/.yavo" ]; then
    printf 'In new shells, also set YAVO_HOME to %s before updating PATH.\n' "$prefix"
fi

#!/bin/sh
# Test only the distributed files, with a private HOME and no checkout as cwd.
set -eu
case "$1" in /*) archive=$1 ;; *) archive=$PWD/$1 ;; esac
if command -v sha256sum >/dev/null; then sha() { sha256sum <"$1" | awk '{print $1}'; }
else sha() { shasum -a 256 <"$1" | awk '{print $1}'; }; fi
[ "$(sha "$archive")" = "$(awk '{print $1}' "$archive.sha256")" ] || exit 1
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export HOME="$work/isolated home"
mkdir "$HOME"
cd "$work"
tar xzf "$archive"
stem=${archive##*/}
cd "${stem%.tar.gz}"
toolchain=$(awk -F= '$1=="host" {host=$2} $1=="zig_version" {zig=$2} END {print "zig-" host "-" zig}' VERSION)
if [ -n "${YAVO_TEST_ZIG_ROOT:-}" ]; then
    mkdir -p "$HOME/.yavo/toolchains"
    ln -s "$YAVO_TEST_ZIG_ROOT/$toolchain" "$HOME/.yavo/toolchains/$toolchain"
fi
unset YAVO_HOME YAVO_ZIG_ARCHIVE
expect_failure() {
    if sh install.sh >"$work/out" 2>&1; then echo "unexpected success: $1"; exit 1; fi
    grep -F "$1" "$work/out" || { cat "$work/out"; exit 1; }
}
cp yavo "$work/original"
echo bad >>yavo
expect_failure 'checksum mismatch: yavo'
cp "$work/original" yavo
cp VERSION "$work/version"
cp SHA256SUMS "$work/sums"
sed 's/^host=.*/host=unsupported/' "$work/version" >VERSION
awk -v digest="$(sha VERSION)" '$2=="VERSION" {$0=digest"  VERSION"} {print}' "$work/sums" >SHA256SUMS
expect_failure 'wrong package architecture'
cp "$work/version" VERSION
cp "$work/sums" SHA256SUMS
export YAVO_HOME="$work/bad zig" YAVO_ZIG_ARCHIVE="$work/original"
expect_failure 'Zig archive checksum mismatch'
[ ! -e "$YAVO_HOME/bin/yavo" ] && [ ! -e "$YAVO_HOME/.install-lock" ] || exit 1
unset YAVO_HOME YAVO_ZIG_ARCHIVE
./yavo check hello.yv
sh install.sh
export PATH="$HOME/.yavo/bin:$PATH"
[ "$(command -v yavo)" = "$HOME/.yavo/bin/yavo" ] || exit 1
[ "$(sha "$HOME/.yavo/bin/yavo")" = "$(sha yavo)" ] || exit 1
expect_failure 'refusing to overwrite yavo'
[ "$(sha "$HOME/.yavo/bin/yavo")" = "$(sha yavo)" ] || exit 1
yavo --version
yavo toolchain status
if [ "${YAVO_INSTALL_ONLY:-}" = 1 ]; then echo 'installation only; did not run hello'; exit 0; fi
cp hello.yv "$work/hello.yv"
cd "$work"
yavo run hello.yv >hello.out
printf 'Hello, Yavo!\n' | cmp - hello.out
cat hello.out

#!/bin/sh
# Fetch a verified native Yavo release; install.sh INSIDE the archive does the installation.
# Keep the call at EOF: a partial pipe must not execute download/install commands.
main() {
    set -eu
    umask 077
    die() { printf 'get-yavo: %s\n' "$*" >&2; exit 1; }
    version=v0.7.0-rc.3
    case "$#:${1:-}" in
        0:) ;;
        1:--help) printf 'Install %s into ${YAVO_HOME:-$HOME/.yavo} (Linux x64 or macOS arm64). Known older releases are kept side-by-side. No sudo.\n' "$version"; return 0 ;;
        *) die 'usage: sh get-yavo.sh [--help]; set YAVO_HOME for a side-by-side install' ;;
    esac

    # Reviewed release archive, current compiler/Zig, and legacy compiler identities.
    case "$(uname -s):$(uname -m)" in
        Linux:x86_64)
            platform=linux-x64; host=x86_64-linux
            digest=9ba7244b00f5d2be6404c70e3183e66174396d91c8abafedd93301f9a77dd3a5
            compiler=c12a1840d97841c33376d44293d8f25c5744a397e2d24262fe544d0648f5d2da
            zig=58959f01285c05a74276f09327b551d42ed6006bf325a78dc661a024e314987b
            rc2=ba12f24dcb06a27007321962df8c9d5edf9de8a98593242569729d7c76c507e2
            rc06=3344e367ee4ff09a2b8ca6170696223f1e8bfd083f6eedd208dc6bbfa7cf082c ;;
        Darwin:arm64)
            platform=macos-arm64; host=aarch64-macos
            digest=0c4182fac59c83ce7486e651ad765e0a0c3987b8427f6e1e99b8e3da8a4575ae
            compiler=c7ae8baa678e9ed550149256ca9ae4f07c6cb39b0c43a1509fe9094739a1cbf9
            zig=bb6397b497438ce9e9d0d668fbfb42e777082f2b0af87ab06dec5ec928e19df5
            rc2=0102168248f998bb37e48006bfeea485dd79074491c8ee42cb45e10bd116d710
            rc06=30a8c732bdf218bd0490af8d02c080793f8f6ebb92a339de7e1c0993559748c1 ;;
        *) die 'no shell package for this host (Linux x64 / macOS arm64 only); on Windows x64 use the release ZIP and install.ps1' ;;
    esac
    prefix=${YAVO_HOME:-"${HOME:?set HOME or YAVO_HOME}/.yavo"}
    while [ "${prefix%/}" != "$prefix" ]; do prefix=${prefix%/}; done
    case "$prefix/" in //|/|*/../*|*/./*) die 'select a non-root absolute YAVO_HOME without . or .. components' ;; /*) ;; *) die 'YAVO_HOME must be an absolute path' ;; esac
    case "$prefix" in *[[:cntrl:]]*) die 'control characters in YAVO_HOME are unsupported' ;; esac
    if command -v sha256sum >/dev/null 2>&1; then sha() { sha256sum < "$1"; }
    elif command -v shasum >/dev/null 2>&1; then sha() { shasum -a 256 < "$1"; }
    else die 'need sha256sum or shasum'; fi
    hash_file() {
        line=$(sha "$1") || return 1
        printf '%s\n' "${line%% *}"
    }
    # Do not run an unknown binary to identify it (--version is not a release tag).
    # Only a new/empty real prefix is writable. Never remove an old installation.
    classify() {
        dir=$1; exe=$dir/bin/yavo
        for part in "$dir" "$dir/bin" "$exe"; do
            if [ -L "$part" ]; then echo occupied; return; fi
        done
        if [ -e "$dir/.install-lock" ] || [ -L "$dir/.install-lock" ]; then echo occupied; return; fi
        if [ -f "$exe" ] && [ -x "$exe" ]; then
            found=$(hash_file "$exe") || die 'cannot read existing compiler'
            case "$found" in
                "$compiler") echo current ;; "$rc2") echo v0.7.0-rc.2 ;; "$rc06") echo v0.6.0-rc.2 ;; *) echo occupied ;;
            esac
            return
        fi
        if [ ! -e "$dir" ]; then echo fresh; return; fi
        if [ -d "$dir" ] && [ -r "$dir" ] && [ -x "$dir" ]; then
            for item in "$dir"/* "$dir"/.[!.]* "$dir"/..?*; do
                if [ -e "$item" ] || [ -L "$item" ]; then echo occupied; return; fi
            done
            echo fresh; return
        fi
        echo occupied
    }
    instructions() {
        # Print literal copy/paste-safe shell commands, including paths with apostrophes.
        quoted=$(printf '%s' "$target" | sed "s/'/'\\\\''/g")
        printf 'Select it in your shell (or enter sh first, then exit to roll back):\n'
        printf "  export YAVO_HOME='%s'\n" "$quoted"
        printf '%s\n' '  export PATH="$YAVO_HOME/bin:$PATH"' '  hash -r; command -v yavo'
        printf 'No shell profile or existing PATH entry has been changed.\n'
    }
    before=$(command -v yavo 2>/dev/null || :)
    printf 'Before install, yavo on inherited PATH: %s\n' "${before:-not found}" >&2
    target=$prefix
    state=$(classify "$target") || exit 1
    case "$state" in
        v0.*)
            target=$prefix-$version
            printf 'Keeping %s at %s; checking side-by-side destination %s\n' "$state" "$prefix" "$target" >&2
            state=$(classify "$target") || exit 1 ;;
    esac
    case "$state" in
        current)
            tool=$target/toolchains/zig-$host-0.17.1
            [ -d "$tool/lib" ] && [ -f "$tool/zig" ] && [ -x "$tool/zig" ] &&
                [ "$(hash_file "$tool/zig")" = "$zig" ] ||
                die 'matching compiler but missing or different Zig; leaving it alone; set YAVO_HOME to an unused directory'
            printf 'Already installed %s at %s/bin/yavo. No changes.\n' "$version" "$target"
            instructions; return 0 ;;
        fresh) ;;
        *) die "refusing to overwrite an unknown, non-empty, linked or busy install at $target; set YAVO_HOME to an unused absolute directory" ;;
    esac
    command -v curl >/dev/null 2>&1 || die 'need curl'
    tmp=${TMPDIR:-/tmp}
    case "$tmp" in /*) ;; *) die 'TMPDIR must be an absolute path' ;; esac
    work=$(mktemp -d "$tmp/get-yavo.XXXXXXXX") || die 'cannot create private temporary directory'
    trap 'rm -rf "$work"' 0
    trap 'exit 1' HUP INT TERM
    stem=yavo-$version-$platform
    archive=$stem.tar.gz
    base=https://github.com/msly/yavo/releases/download/$version
    fetch() {
        curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
            --output "$work/$1" "$base/$1"
    }
    printf 'Fetching Yavo %s (%s)\n' "$version" "$platform" >&2
    fetch "$archive.sha256" || die 'could not download release checksum'
    printf '%s  %s\n' "$digest" "$archive" | cmp -s - "$work/$archive.sha256" ||
        die 'release checksum file does not match the pinned digest and archive name'
    fetch "$archive" || die 'could not download native archive'
    actual=$(hash_file "$work/$archive") || die 'failed to hash native archive'
    [ "$actual" = "$digest" ] || die 'native archive SHA-256 mismatch'
    unset TAR_OPTIONS
    tar -xzf "$work/$archive" -C "$work" || die 'could not unpack verified archive'
    bundle=$work/$stem
    [ "$(hash_file "$bundle/yavo")" = "$compiler" ] &&
        grep -Fxq "host=$host" "$bundle/VERSION" && grep -Fxq "version=$version" "$bundle/VERSION" &&
        grep -Fxq "zig_version=0.17.1" "$bundle/VERSION" && grep -Fxq "zig_binary_sha256=$zig" "$bundle/VERSION" ||
        die 'bundle identity does not agree with the bootstrap pins'
    # The pinned archive's installer checks its payload and Zig, refuses overwrite,
    # and does not change the caller's PATH/profile. Do not read pipeline input.
    [ "$(classify "$target")" = fresh ] || die 'installation destination changed; nothing replaced'
    YAVO_HOME=$target sh "$work/$stem/install.sh" </dev/null || return $?
    instructions
}
main "$@"

#!/bin/sh
# Fetch a verified native Yavo release and activate it at a fixed prefix.
# Keep the call at EOF: a partial pipe must not execute download/install commands.
main() {
    set -eu
    umask 077
    die() { printf 'get-yavo: %s\n' "$*" >&2; exit 1; }
    usage() {
        printf '%s\n' 'usage: sh get-yavo.sh [--prerelease | --version vX.Y.Z[-prerelease] | --rollback TAG | --help]'
        printf '%s\n' 'Default: latest published stable release. --prerelease: newest published prerelease.' \
            'Set YAVO_HOME to choose an absolute installation prefix. Requires curl and jq for release discovery.' \
            'Upgrade a recognized installation in place; retain previous versions for explicit rollback. No sudo.'
    }
    mode=stable; requested=
    case "$#:${1:-}" in
        0:) ;;
        1:--help) usage; return 0 ;;
        1:--prerelease) mode=prerelease ;;
        2:--version) mode=exact; requested=$2 ;;
        2:--rollback) mode=rollback; requested=$2 ;;
        *) usage >&2; die 'invalid arguments' ;;
    esac
    valid_version() {
        case "$1" in *[!0-9A-Za-z.-]*) return 1 ;; esac
        [ "${#1}" -le 96 ] && printf '%s\n' "$1" | grep -Eq '^v(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?$'
    }
    case "$mode" in exact|rollback) valid_version "$requested" || die 'invalid release version' ;; esac
    case "$(uname -s):$(uname -m)" in
        Linux:x86_64)
            platform=linux-x64; host=x86_64-linux
            old_zig=58959f01285c05a74276f09327b551d42ed6006bf325a78dc661a024e314987b
            rc3=c12a1840d97841c33376d44293d8f25c5744a397e2d24262fe544d0648f5d2da
            rc2=ba12f24dcb06a27007321962df8c9d5edf9de8a98593242569729d7c76c507e2
            rc06=3344e367ee4ff09a2b8ca6170696223f1e8bfd083f6eedd208dc6bbfa7cf082c
            rc061=5ed2f8e26e3a4f6d0ad32e6dd772a49dccb3b612b46870ca195517e4ab372e19
            rc2_archive=bd418c3d8cfdb057ddf71da787450743d1d232b644eca916281a723479cba086
            rc06_archive=42d15b947bfe7e6066db61d798372e27fddf9e27a1a8a3ec5720370c896495e8
            rc061_archive=fabb8995b018c2e89fbb3dc31b15f46a05d8dd2beb3a77ed6062586a9b914e9c
            rc3_archive=9ba7244b00f5d2be6404c70e3183e66174396d91c8abafedd93301f9a77dd3a5 ;;
        Darwin:arm64)
            platform=macos-arm64; host=aarch64-macos
            old_zig=bb6397b497438ce9e9d0d668fbfb42e777082f2b0af87ab06dec5ec928e19df5
            rc3=c7ae8baa678e9ed550149256ca9ae4f07c6cb39b0c43a1509fe9094739a1cbf9
            rc2=0102168248f998bb37e48006bfeea485dd79074491c8ee42cb45e10bd116d710
            rc06=30a8c732bdf218bd0490af8d02c080793f8f6ebb92a339de7e1c0993559748c1
            rc061=a16ec3e08d5ce69004f65940de3ceac274efa7500a78e061d38a3ff3c51e8acb
            rc2_archive=575b01a1d785c8ca6dc13b568d8a3ebc1bcbed49918cd569d9e963dcd59ac0dd
            rc06_archive=d4302d663180d19db80e445632759087c99c5a903dc2a3295db6b99389f59165
            rc061_archive=f548d0f0e683798a8802416d3a527cb4c7e877b34dc994691012087c97a96483
            rc3_archive=0c4182fac59c83ce7486e651ad765e0a0c3987b8427f6e1e99b8e3da8a4575ae ;;
        *) die 'no shell package for this host (Linux x64 / macOS arm64 only); on Windows x64 use the release ZIP and install.ps1' ;;
    esac
    prefix=${YAVO_HOME:-"${HOME:?set HOME or YAVO_HOME}/.yavo"}
    while [ "${prefix%/}" != "$prefix" ]; do prefix=${prefix%/}; done
    case "$prefix/" in //|/|*//*|*/../*|*/./*) die 'select a non-root absolute YAVO_HOME without . or .. components' ;; /*) ;; *) die 'YAVO_HOME must be an absolute path' ;; esac
    case "$prefix" in *[[:cntrl:]]*) die 'control characters in YAVO_HOME are unsupported' ;; esac
    if command -v sha256sum >/dev/null 2>&1; then sha() { sha256sum < "$1"; }
    elif command -v shasum >/dev/null 2>&1; then sha() { shasum -a 256 < "$1"; }
    else die 'need sha256sum or shasum'; fi
    hash_file() (
        line=$(sha "$1") || exit 1
        printf '%s\n' "${line%% *}"
    )
    is_hash() { [ "${#1}" = 64 ] && printf '%s\n' "$1" | grep -Eq '^[0-9a-f]{64}$'; }
    present() { [ -e "$1" ] || [ -L "$1" ]; }
    real_dir() { [ -d "$1" ] && [ ! -L "$1" ]; }
    real_file() { [ -f "$1" ] && [ ! -L "$1" ]; }
    safe_path() (
        p=$1
        while [ "$p" != / ]; do
            if present "$p"; then real_dir "$p" || exit 1; fi
            p=${p%/*}; p=${p:-/}
        done
    )
    safe_path "$prefix" || die 'refusing to overwrite a linked or non-directory install path'
    real_dir "${prefix%/*}/" || die 'installation parent must already exist'
    bin=$prefix/bin; exe=$bin/yavo; tools=$prefix/toolchains
    store=$prefix/.get-yavo; releases=$store/releases
    marker='yavo-bootstrap-1'
    check_store() {
        real_dir "$store" && real_dir "$releases" && real_file "$store/FORMAT" &&
            [ "$(cat "$store/FORMAT")" = "$marker" ]
    }
    legacy_version() {
        case "$1" in
            "$rc3") echo v0.7.0-rc.3 ;; "$rc2") echo v0.7.0-rc.2 ;;
            "$rc06") echo v0.6.0-rc.2 ;; "$rc061") echo v0.6.0-rc.1 ;; *) return 1 ;;
        esac
    }
    verify_zig() (
        path=$1; digest=$2
        real_dir "$path" && real_dir "$path/lib" && real_file "$path/zig" && [ -x "$path/zig" ] &&
            [ "$(hash_file "$path/zig")" = "$digest" ]
    )
    field() { awk -F= -v key="$2" '$1 == key {n++; value=substr($0,length(key)+2)} END {if(n!=1) exit 1; print value}' "$1"; }
    # Internal release checksums cover the complete package (including docs and installer).
    package_info() (
        d=$1; tag=$2
        real_dir "$d" || exit 1
        for f in AGENTS.md LICENSE VERSION hello.yv install.sh toolchain.lock yavo SHA256SUMS; do
            real_file "$d/$f" || exit 1
        done
        [ -x "$d/yavo" ] || exit 1
        for f in AGENTS.md LICENSE VERSION hello.yv install.sh toolchain.lock yavo; do
            h=$(hash_file "$d/$f") || exit 1
            printf '%s  %s\n' "$h" "$f"
        done | cmp -s - "$d/SHA256SUMS" || exit 1
        [ "$(field "$d/VERSION" format)" = yavo-native-1 ] &&
            [ "$(field "$d/VERSION" version)" = "$tag" ] &&
            [ "$(field "$d/VERSION" host)" = "$host" ] || exit 1
        rev=$(field "$d/VERSION" commit) || exit 1
        [ "${#rev}" = 40 ] && printf '%s\n' "$rev" | grep -Eq '^[0-9a-f]{40}$' || exit 1
        zv=$(field "$d/VERSION" zig_version) || exit 1
        case "$zv" in *[!0-9A-Za-z.-]*) exit 1 ;; esac
        [ "${#zv}" -le 96 ] && printf '%s\n' "$zv" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$' || exit 1
        zh=$(field "$d/VERSION" zig_binary_sha256) || exit 1
        is_hash "$zh" || exit 1
        ch=$(hash_file "$d/yavo") || exit 1
        printf '%s %s %s\n' "$ch" "$zv" "$zh"
    )
    # Output: tag compiler_sha zig_version zig_sha archive_sha. The legacy marker
    # denotes a preserved old executable, not a verified full archive.
    record_info() (
        tag=$1; d=$releases/$tag
        valid_version "$tag" && check_store && real_dir "$d" || exit 1
        real_file "$d/yavo" && [ -x "$d/yavo" ] || exit 1
        if present "$d/LEGACY"; then
            real_file "$d/LEGACY" && [ "$(cat "$d/LEGACY")" = "$marker" ] || exit 1
            ch=$(hash_file "$d/yavo") || exit 1
            [ "$(legacy_version "$ch")" = "$tag" ] || exit 1
            printf '%s %s 0.17.1 %s legacy\n' "$tag" "$ch" "$old_zig"
        else
            real_file "$d/ARCHIVE_SHA256" || exit 1
            ah=$(cat "$d/ARCHIVE_SHA256") || exit 1
            is_hash "$ah" || exit 1
            info=$(package_info "$d" "$tag") || exit 1
            printf '%s %s %s\n' "$tag" "$info" "$ah"
        fi
    )
    active_info() (
        for dir in "$bin" "$tools"; do
            if present "$dir"; then real_dir "$dir" || exit 1; fi
        done
        if present "$store"; then check_store || exit 1; fi
        if [ -L "$exe" ]; then
            link=$(readlink "$exe") || exit 1
            case "$link" in ../.get-yavo/releases/*/yavo) tag=${link#../.get-yavo/releases/}; tag=${tag%/yavo} ;; *) exit 1 ;; esac
            info=$(record_info "$tag") || exit 1
        elif real_file "$exe" && [ -x "$exe" ]; then
            ch=$(hash_file "$exe") || exit 1
            tag=$(legacy_version "$ch") || exit 1
            info="$tag $ch 0.17.1 $old_zig legacy"
        elif present "$exe"; then exit 1
        else
            if present "$prefix"; then
                real_dir "$prefix" || exit 1
                for item in "$prefix"/* "$prefix"/.[!.]* "$prefix"/..?*; do
                    if ! present "$item"; then continue; fi
                    case "$item" in
                        "$prefix/.install-lock") [ "${locked:-}" = yes ] || exit 1 ;;
                        "$store"|"$bin"|"$tools") check_store || exit 1 ;;
                        *) exit 1 ;;
                    esac
                done
            fi
            echo fresh; exit 0
        fi
        set -- $info
        verify_zig "$tools/zig-$host-$3" "$4" || exit 1
        printf '%s\n' "$info"
    )
    before=$(command -v yavo 2>/dev/null || :)
    printf 'Before install, yavo on inherited PATH: %s\n' "${before:-not found}" >&2
    if present "$prefix/.install-lock"; then die 'another install or stale .install-lock; nothing changed'; fi
    original=$(active_info) || die "refusing to overwrite an unknown, modified or linked install at $prefix; set YAVO_HOME to an unused directory"
    work=; stage=; activation=; toolstage=; recordstage=; locked=; committed=
    cleanup() {
        result=$?
        trap - 0
        cleanup_failed=
        for private in "${activation:-}" "${toolstage:-}" "${recordstage:-}" "${stage:-}" "${work:-}"; do
            if [ -n "$private" ] && ! rm -rf "$private"; then cleanup_failed=yes; fi
        done
        if [ -n "${locked:-}" ] && ! rmdir "$prefix/.install-lock"; then cleanup_failed=yes; fi
        if [ -n "$cleanup_failed" ]; then
            if [ -n "${committed:-}" ]; then
                printf 'get-yavo: activation committed, but private cleanup failed; inspect the active compiler and stale lock.\n' >&2
            else
                printf 'get-yavo: private cleanup failed; inspect the stale lock.\n' >&2
            fi
            [ "$result" -ne 0 ] || result=1
        fi
        exit "$result"
    }
    trap cleanup 0
    trap 'exit 1' HUP INT TERM
    setup_work() {
        tmp=${TMPDIR:-/tmp}
        case "$tmp" in /*) ;; *) die 'TMPDIR must be an absolute path' ;; esac
        work=$(mktemp -d "$tmp/get-yavo.XXXXXXXX") || die 'cannot create private temporary directory'
    }
    setup_lock() {
        safe_path "$prefix" || die 'installation destination changed'
        if ! present "$prefix"; then mkdir "$prefix" || die 'cannot create installation prefix'; fi
        real_dir "$prefix" && mkdir "$prefix/.install-lock" || die 'another install or stale .install-lock'
        locked=yes
        [ "$(active_info)" = "$original" ] || die 'installation changed while checking release; retry'
    }
    instructions() {
        quoted=$(printf '%s' "$prefix" | sed "s/'/'\\\\''/g")
        printf 'The active compiler is %s/bin/yavo. If this bin directory is already on PATH, no change is needed.\n' "$prefix"
        printf "  export YAVO_HOME='%s'\n" "$quoted"
        printf '%s\n' '  export PATH="$YAVO_HOME/bin:$PATH"' '  hash -r; command -v yavo' 'No shell profile or existing PATH entry has been changed.'
        if [ -n "${previous:-}" ]; then
            printf 'Previous compiler retained. Roll back explicitly with this script and --rollback %s.\n' "$previous"
        fi
    }
    # Only this symlink is switched. All versions' verified payloads and
    # toolchains stay at the same prefix. Never switch an unknown installation.
    activate() {
        # Stage in bin itself, so even a separate bin mount cannot cause a
        # cross-filesystem mv fallback to copy/unlink at the commit point.
        activation=$(mktemp -d "$bin/.get-yavo-activate.XXXXXXXX") || die 'cannot stage activation'
        link=../.get-yavo/releases/$version/yavo
        ln -s "$link" "$activation/active" || die 'cannot stage compiler link'
        [ "$(active_info_with_stage)" = "$original" ] || die 'active compiler changed; nothing replaced'
        if [ "$original" = fresh ]; then
            ln -s "$link" "$exe" || die 'destination occupied; nothing replaced'
        else
            mv -f "$activation/active" "$exe" || die 'could not switch compiler; old version retained'
        fi
        committed=yes
        printf 'Active Yavo %s at %s\n' "$version" "$exe"
        printf 'Version files: %s\n' "$releases/$version"
        instructions
    }
    # With a staged fresh install, the prefix contains managed files and its
    # private stage. Only the active path itself must still be absent.
    active_info_with_stage() {
        if [ "$original" = fresh ]; then
            if ! present "$exe" && real_dir "$bin" && real_dir "$tools" && check_store; then echo fresh; else return 1; fi
        else active_info
        fi
    }
    previous=
    if [ "$mode" = rollback ]; then
        [ "$original" != fresh ] && [ -L "$exe" ] || die 'rollback requires a bootstrap-managed active compiler'
        version=$requested
        setup_lock
        info=$(record_info "$version") || die 'no verified retained version for rollback'
        set -- $info
        verify_zig "$tools/zig-$host-$3" "$4" || die 'retained toolchain is missing or modified'
        previous=${original%% *}
        if [ "$previous" = "$version" ]; then printf 'Already installed %s. No changes.\n' "$version"; previous=; instructions; return 0; fi
        activate; return
    fi

    command -v curl >/dev/null 2>&1 || die 'need curl'
    command -v jq >/dev/null 2>&1 || die 'need jq for release discovery (install it separately; no package manager is run)'
    setup_work
    api=https://api.github.com/repos/msly/yavo/releases
    fetch_api() {
        code=$(curl -q --silent --show-error --location --proto '=https' --proto-redir '=https' \
            --max-time 60 --output "$2" --write-out '%{http_code}' "$1") || die 'could not query GitHub release metadata'
        if [ "$code" = 404 ] && [ "$mode" = stable ]; then die 'no published stable release found; choose --prerelease explicitly'; fi
        [ "$code" = 200 ] || die "GitHub release query failed (HTTP $code)"
    }
    case "$mode" in
        stable) fetch_api "$api/latest" "$work/release.json" ;;
        exact) fetch_api "$api/tags/$requested" "$work/release.json" ;;
        prerelease)
            page=1
            while :; do
                fetch_api "$api?per_page=100&page=$page" "$work/page-$page.json"
                count=$(jq -er 'if type == "array" then length else error("expected release list") end' "$work/page-$page.json") || die 'invalid release list'
                [ "$count" -eq 100 ] || break
                page=$((page + 1)); [ "$page" -le 10 ] || die 'too many release pages; use --version TAG'
            done
            jq -es 'add | map(select(.draft == false and .prerelease == true and (.published_at|type=="string"))) | sort_by(.published_at, .id) | last // empty' "$work"/page-*.json > "$work/release.json" ||
                die 'no published prerelease found' ;;
    esac
    version=$(jq -er 'select(.draft == false and (.prerelease|type=="boolean") and (.published_at|type=="string")) | .tag_name | strings' "$work/release.json") || die 'not a published release'
    valid_version "$version" || die 'release tag is not a supported version'
    [ -z "$requested" ] || [ "$version" = "$requested" ] || die 'release tag mismatch'
    case "$version" in *-*) is_pre=true ;; *) is_pre=false ;; esac
    [ "$(jq -er '.prerelease|tostring' "$work/release.json")" = "$is_pre" ] || die 'release channel and tag disagree'
    [ "$mode" != stable ] || [ "$is_pre" = false ] || die 'no stable release found; choose --prerelease explicitly'
    [ "$mode" != prerelease ] || [ "$is_pre" = true ] || die 'not a prerelease'
    if [ "$original" != fresh ]; then
        previous=${original%% *}
        # SemVer precedence; never silently downgrade, even across channels.
        cmp_version=$(jq -ner --arg new "$version" --arg old "$previous" '
            def rank:
                capture("^v(?<a>[0-9]+)\\.(?<b>[0-9]+)\\.(?<c>[0-9]+)(?:-(?<p>.*))?$") |
                [(.a|tonumber),(.b|tonumber),(.c|tonumber),
                (if .p==null then [1] else [0]+(.p|split(".")|map(if test("^[0-9]+$") then [0,(sub("^0+";"")|length),sub("^0+";"")] else [1,.] end)) end)];
            if ($new|rank) < ($old|rank) then "older" else "ok" end') || die 'could not compare release versions'
        [ "$cmp_version" = ok ] || die "refusing to downgrade $previous to $version; choose an appropriate channel or --rollback"
    fi
    stem=yavo-$version-$platform; archive=$stem.tar.gz
    base=https://github.com/msly/yavo/releases/download/$version
    asset_digest() (
        value=$(jq -er --arg name "$1" --arg url "$base/$1" '
            [.assets[] | select(.name==$name and .browser_download_url==$url and .state=="uploaded" and (.size|type=="number") and .size>0)] |
            if length==1 then .[0].digest else error("missing or ambiguous asset") end |
            strings | select(test("^sha256:[0-9a-f]{64}$")) | ltrimstr("sha256:")' "$work/release.json") || exit 1
        is_hash "$value" && printf '%s\n' "$value"
    )
    digest=$(asset_digest "$archive") || die 'missing verified native archive in the published release'
    checksum_digest=$(asset_digest "$archive.sha256") || die 'missing verified detached checksum in the published release'
    case "$version" in
        v0.7.0-rc.3) pinned=$rc3_archive ;; v0.7.0-rc.2) pinned=$rc2_archive ;;
        v0.6.0-rc.2) pinned=$rc06_archive ;; v0.6.0-rc.1) pinned=$rc061_archive ;;
        *) pinned= ;;
    esac
    [ -z "$pinned" ] || [ "$digest" = "$pinned" ] || die 'historical release archive digest changed'
    setup_lock
    if [ "$previous" = "$version" ]; then
        set -- $original
        [ "$5" = legacy ] || [ "$5" = "$digest" ] || die 'same release tag now has different archive bytes; refusing replacement'
        printf 'Already installed %s at %s. No package download or changes.\n' "$version" "$exe"
        previous=; instructions; return 0
    fi
    fetch() {
        curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
            --max-time 180 --output "$work/$1" "$base/$1"
    }
    printf 'Fetching Yavo %s (%s)\n' "$version" "$platform" >&2
    fetch "$archive.sha256" || die 'could not download release checksum'
    [ "$(hash_file "$work/$archive.sha256")" = "$checksum_digest" ] &&
        printf '%s  %s\n' "$digest" "$archive" | cmp -s - "$work/$archive.sha256" ||
        die 'release checksum file does not match GitHub asset digest and archive name'
    fetch "$archive" || die 'could not download native archive'
    [ "$(hash_file "$work/$archive")" = "$digest" ] || die 'native archive SHA-256 mismatch'
    unset TAR_OPTIONS
    # Reject unexpected paths and non-regular entries before extracting.
    expected=$(for f in AGENTS.md LICENSE SHA256SUMS VERSION hello.yv install.sh toolchain.lock yavo; do printf '%s/%s\n' "$stem" "$f"; done)
    tar -tzf "$work/$archive" > "$work/entries" || die 'invalid native archive'
    [ "$(LC_ALL=C sort "$work/entries")" = "$expected" ] || die 'unexpected archive members'
    tar -tvzf "$work/$archive" > "$work/types" || die 'invalid native archive'
    awk 'substr($0,1,1)!="-" {bad=1} END {exit (bad || NR!=8)}' "$work/types" || die 'non-regular archive member'
    tar -xzf "$work/$archive" -C "$work" || die 'could not unpack verified archive'
    bundle=$work/$stem
    info=$(package_info "$bundle" "$version") || die 'invalid native package identity or checksum'
    set -- $info; new_compiler=$1; zig_version=$2; zig_digest=$3
    if [ "$version" = v0.7.0-rc.3 ]; then
        [ "$new_compiler" = "$rc3" ] && [ "$zig_version" = 0.17.1 ] && [ "$zig_digest" = "$old_zig" ] || die 'RC3 package identity changed'
    fi
    toolname=zig-$host-$zig_version
    if present "$tools/$toolname"; then
        verify_zig "$tools/$toolname" "$zig_digest" || die 'existing Zig at this version differs; leaving it alone'
    fi
    stage=$(mktemp -d "$prefix/.get-yavo-stage.XXXXXXXX") || die 'cannot create private install stage'
    mkdir -p "$stage/install/toolchains"
    # Reuse only the matching original toolchain and never modify it.
    if present "$tools/$toolname"; then ln -s "$tools/$toolname" "$stage/install/toolchains/$toolname"; fi
    printf 'Preparing and testing %s before activation\n' "$version" >&2
    if ! YAVO_HOME=$stage/install sh "$bundle/install.sh" </dev/null > "$stage/install.log" 2>&1; then
        cat "$stage/install.log" >&2
        die 'bundled installer failed; old compiler unchanged'
    fi
    [ "$(hash_file "$stage/install/bin/yavo")" = "$new_compiler" ] || die 'installed compiler differs from package'
    YAVO_HOME=$stage/install YAVO_CC= YAVO_CACHE_DIR= XDG_CACHE_HOME=$stage/cache \
        ZIG_GLOBAL_CACHE_DIR=$stage/zig-global ZIG_LOCAL_CACHE_DIR=$stage/zig-local \
        "$stage/install/bin/yavo" run "$bundle/hello.yv" </dev/null > "$stage/hello.out" ||
        die 'new compiler failed Hello; old compiler unchanged'
    printf 'Hello, Yavo!\n' | cmp -s - "$stage/hello.out" || die 'new compiler produced unexpected Hello output'
    # Store the complete verified package; a legacy compiler never had installed
    # VERSION/guide files, so only its original bytes and known identity are saved.
    if ! present "$store"; then
        mkdir "$store" && mkdir "$releases" && printf '%s\n' "$marker" > "$store/FORMAT" || die 'cannot create version store'
    fi
    check_store || die 'unknown version store'
    recordstage=$(mktemp -d "$releases/.stage.XXXXXXXX") || die 'cannot stage version records'
    if [ "$original" != fresh ] && [ ! -L "$exe" ]; then
        set -- $original; old_tag=$1; old_digest=$2
        if present "$releases/$old_tag"; then
            saved=$(record_info "$old_tag") || die 'invalid existing backup'
            set -- $saved; [ "$2" = "$old_digest" ] || die 'existing backup has different compiler'
        else
            mkdir "$recordstage/backup"
            cp -p "$exe" "$recordstage/backup/yavo"
            [ "$(hash_file "$recordstage/backup/yavo")" = "$old_digest" ] || die 'old compiler changed during backup'
            printf '%s\n' "$marker" > "$recordstage/backup/LEGACY"
            mv "$recordstage/backup" "$releases/$old_tag" || die 'could not retain previous compiler'
        fi
    fi
    if ! present "$bin"; then mkdir "$bin"; fi
    if ! present "$tools"; then mkdir "$tools"; fi
    real_dir "$bin" && real_dir "$tools" || die 'installation directory changed'
    if ! present "$tools/$toolname"; then
        verify_zig "$stage/install/toolchains/$toolname" "$zig_digest" || die 'invalid staged Zig'
        # Copy/move to a private sibling first if the toolchains directory
        # happens to live on another filesystem; publish only the complete tree.
        toolstage=$(mktemp -d "$tools/.get-yavo-tool.XXXXXXXX") || die 'cannot stage toolchain'
        mv "$stage/install/toolchains/$toolname" "$toolstage/$toolname" &&
            verify_zig "$toolstage/$toolname" "$zig_digest" &&
            mv "$toolstage/$toolname" "$tools/$toolname" || die 'could not publish toolchain'
    fi
    verify_zig "$tools/$toolname" "$zig_digest" || die 'could not verify target Zig'
    if present "$releases/$version"; then
        saved=$(record_info "$version") || die 'invalid retained release'
        [ "$saved" = "$version $new_compiler $zig_version $zig_digest $digest" ] || die 'retained release has different identity'
    else
        printf '%s\n' "$digest" > "$bundle/ARCHIVE_SHA256"
        mv "$bundle" "$recordstage/package" &&
            [ "$(package_info "$recordstage/package" "$version")" = "$info" ] &&
            mv "$recordstage/package" "$releases/$version" || die 'could not retain verified release'
    fi
    [ "$(record_info "$version")" = "$version $new_compiler $zig_version $zig_digest $digest" ] || die 'release record verification failed'
    activate
}
main "$@"

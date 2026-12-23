# Native compiler packages

Each native archive includes an offline `AGENTS.md` language reference at its root. Give it to your coding agent or read it alongside `hello.yv`; it covers the syntax, ownership, common library calls, and the supported CLI. The release pipeline compiles and checks the guide against the packaged compiler.

**Do not download GitHub's automatic “Source code” archive for this path.** Look for an asset named `yavo-<version>-linux-x64.tar.gz`, `yavo-<version>-macos-arm64.tar.gz` or `yavo-<version>-windows-x64.zip`. Availability depends on the release. Historical specification tags are not binary releases. This packaging workflow does not assert that any particular tag has been published.

The archive contains the native compiler, installer, `AGENTS.md`, `hello.yv`, `VERSION`, `toolchain.lock`, `LICENSE` and internal `SHA256SUMS`. A detached `.sha256` covers the compressed archive. Verify the archive **before** running anything. These are integrity checks, not signatures. Only use trusted release assets. The installation step uses **the installer inside the verified archive**, with all its files present. The optional [shell bootstrap](../get-yavo.sh) retrieves that archive; it is not a release asset. The installer never rewrites your profile or replaces an existing compiler. The default examples below assume `YAVO_HOME` is unset.

Package identity is the archive's verified `VERSION`: `version`, `commit`,
`host` and the Zig fields. `yavo --version` reports the embedded compiler,
Zig and runtime identity; it does not report the release tag. Tagless
builds remain `snapshot-<12-char SHA>`; trial builds have unverified
commit identity. See the [0.7.0 candidate guide](v0.7.0-compatibility.md)
before migrating from 0.6.0-rc.2.

The examples below use [v0.7.0-rc.3](https://github.com/msly/yavo/releases/tag/v0.7.0-rc.3), a prerelease, not a stable release.

## One-command install: Linux x64 / macOS arm64

With Bash available, the one-liner runs the installer with POSIX sh and propagates download failures:

```sh
bash -o pipefail -c 'curl -qfsSL --proto "=https" --proto-redir "=https" https://raw.githubusercontent.com/msly/yavo/main/get-yavo.sh | sh'
```

To inspect first (or if Bash is unavailable), use a **new empty directory** and download the script, then review it before running:

```sh
curl -qfsSL --proto '=https' --proto-redir '=https' https://raw.githubusercontent.com/msly/yavo/main/get-yavo.sh -o get-yavo.sh
# Review get-yavo.sh, then run it:
sh get-yavo.sh
```
 The URL above tracks
the repository's current installer; for an immutable script, substitute a reviewed
**commit containing the script** for `main`. The script pins the tag, the exact
native archive name, and its published SHA-256 for each supported host (it does
not choose GitHub's “latest” release). It rejects both a mismatched checksum
file and a mismatched archive before extraction. This is not a publisher signature.
The bundled installer then verifies its payload and the locked Zig as below.
No sudo or profile edits. Windows users should follow the PowerShell steps below.

### If Yavo is already installed

- The selected prefix is `${YAVO_HOME:-$HOME/.yavo}`. On first install it must be new or an empty real directory. An exact RC3 compiler plus the expected executable Zig and its lib directory is a no-op, even without network. This checks the two executable hashes, not every installed library.
- At that prefix, the published Linux/macOS compiler bytes for v0.7.0-rc.2 and v0.6.0-rc.2 are recognized without executing them. The entire old installation stays put; RC3 is installed into **`<prefix>-v0.7.0-rc.3`**. An already complete identical sibling is reused; an occupied sibling is never replaced. A failed transfer or checksum does not modify the old version. A late failure of the bundled installer can leave staging subdirectories or a verified Zig in the new prefix.
- Custom builds, unrecognized contents, busy prefixes, and symlink-managed installation slots are **not adopted or overwritten**. Use a new explicit absolute `YAVO_HOME` to opt into a separate installation. A `yavo` found elsewhere on `PATH` is reported, not executed, modified or automatically selected. Use a trusted parent directory not writable by others.
- Copy the activation lines **printed for your actual destination**. To try with exact rollback, first start a child shell with `sh`, paste those lines, then type `exit` when done. For example, for an upgrade from the default RC2 install:

```sh
sh
export YAVO_HOME="$HOME/.yavo-v0.7.0-rc.3"
export PATH="$YAVO_HOME/bin:$PATH"
hash -r; command -v yavo
yavo --version
exit
hash -r; command -v yavo  # original shell, original PATH and YAVO_HOME
```

Running a script or a curl pipeline cannot update the parent shell. Persist the exports yourself only after testing.

## Linux x64 / macOS arm64

Example names below are placeholders; substitute your downloaded version. Use `shasum -a 256 -c` instead of `sha256sum -c` on macOS. On Linux, tar with xz support, curl, a SHA-256 utility and standard shell tools suffice.

```sh
name=yavo-v0.7.0-rc.3-linux-x64  # macOS arm64: yavo-v0.7.0-rc.3-macos-arm64
sha256sum -c "$name.tar.gz.sha256"
tar -xzf "$name.tar.gz"
cd "$name"
./yavo check hello.yv
sh install.sh
export PATH="$HOME/.yavo/bin:$PATH"
yavo run hello.yv
# Hello, Yavo!
```

`check` and `--version` need no backend. The installer reuses an existing matching Zig under `$YAVO_HOME/toolchains` or fetches the exact archive from ziglang.org. The bundled lock pins the official archive hash; the package also checks the extracted executable digest and version. To install offline, set `YAVO_ZIG_ARCHIVE` to the **absolute path** of the original, unmodified host archive before installing. An existing toolchain's lib directory must be present and trusted; reusing it does not re-hash every library file.

No profile files are modified. To persist the default installation, put `export PATH="$HOME/.yavo/bin:$PATH"` in your own shell startup file. For a side-by-side upgrade, choose an **unused** directory and run:

```sh
export YAVO_HOME="$HOME/.yavo-vX.Y.Z"
sh install.sh
export PATH="$YAVO_HOME/bin:$PATH"
yavo run hello.yv
```

After verification, put the two export lines, in that order, in `~/.bashrc` or `~/.zshrc`. To roll back, restore the old export lines and start a new shell. A failed download or validation does not replace an existing compiler. A checked Zig directory may remain if the last installation step fails. Never point the installer at a directory writable by other users.

## Windows x64

Use native x64 PowerShell and the built-in `tar.exe` on recent Windows. No elevated shell, profile changes or execution-policy changes are required by the installer. If local policy restricts downloaded scripts, follow your organization's review process.

```powershell
$name = 'yavo-v0.7.0-rc.3-windows-x64'
$hash = (Get-Content -Raw "$name.zip.sha256").Substring(0,64)
if ((Get-FileHash "$name.zip" -Algorithm SHA256).Hash -ne $hash) { throw 'Bad archive' }
Expand-Archive -LiteralPath "$name.zip" -DestinationPath .
Set-Location $name
.\yavo.exe check hello.yv
.\install.ps1
$env:Path = "$env:USERPROFILE\.yavo\bin;$env:Path"
(Get-Command yavo).Source  # expect %USERPROFILE%\.yavo\bin\yavo.exe
yavo run hello.yv
# Hello, Yavo!
```

To persist, add the Path line to your own PowerShell profile. For a separate version set `$env:YAVO_HOME = "$env:USERPROFILE\.yavo-vX.Y.Z"` before installation and use `$env:Path = "$env:YAVO_HOME\bin;$env:Path"` instead. Persist both lines only after testing. Revert them to switch back. For offline setup, set `$env:YAVO_ZIG_ARCHIVE` to the full path of the original pinned ZIP.

## Maintainers

- The standalone bootstrap is served from repository source, not as an eighth asset. For a new default release, review its public checksums and update the tag, archive/compiler/Zig identity pins, supported legacy compiler identities, tests and examples together. `python3 -B tools/release/test_get_yavo.py` runs offline controls; prefix with `YAVO_TEST_LIVE_BOOTSTRAP=1` on a supported host to also install from GitHub, run Hello, and exercise a real RC2 → RC3 upgrade and rollback in private homes.

- `python3 -B tools/release/test_release.py` tests the packaging contract with synthetic files. No matrix or toolchain build is involved.
- `python3 -B tools/release/package.py` builds a new **snapshot** from the committed C seed in a clean Git checkout. `--tag vX.Y.Z` also accepts a prerelease label such as `v0.7.0-rc.2`; either form requires the exact existing tag ref to resolve to the clean checkout’s HEAD. `--trial <existing-seed-directory>` is deliberately separate: it rechecks the binary, C fixed point and Zig against the existing receipt but sets `commit=unverified` and names the result `trial-<binary-digest-prefix>`. Never treat that as evidence for a current revision.
- The [native workflow](../.github/workflows/native-release.yml) has two modes. Pushes **only** to `release/native-bundles`, or manual runs with both inputs blank (including on tags), produce read-only snapshots, never a release. The combined `snapshot-<full SHA>` Actions artifact contains three archives, three detached checksums and `SHA256SUMS`. The filenames include the short SHA. Unzip the Actions artifact first, then use the matching archive and checksum above.
- Each host builds with `seed.py build --require-current` from this exact checkout. It verifies the bundle, installs in an isolated default home containing spaces, checks that PATH resolves to the installed compiler, refuses overwrite and runs `hello.yv` outside the checkout. The Windows test uses `Expand-Archive`, a temporary `USERPROFILE` and `Get-Command yavo`. An install-only result does not count. This is not a substitute for language validation.
- Draft staging is a separate, explicit manual run. Once the workflow is on the default branch and a reviewed **existing** version tag and an unpublished draft for that tag are available, select the tag as the workflow ref and enter both its exact name and numeric draft ID. For example: `gh workflow run native-release.yml --ref vX.Y.Z -f release_tag=vX.Y.Z -f draft_id=123456`. Do not publish the draft while staging is in progress. A branch dispatch with a version input, a moved tag, or a missing or incorrect draft ID will fail. Tag pushes and publication events do not invoke this workflow.
- All three hosts must pass on that SHA and tag in the same run. Before any upload, assembly verifies the archives, detached and internal checksums, host, version, commit, installer, lock, example and each matching Hello receipt. The job checks the live tag and draft ID, skips only byte-identical assets, refuses unexpected or changed files, and rechecks the seven remote SHA-256 digests. Uploads are **not atomic**. Leave a partial draft unpublished; inspect errors and never silently replace assets. Rebuilds may differ byte-for-byte, in which case use a clean draft after review.
- No code here creates a tag or release, edits a published version, or publishes the draft. After a green staging run, independently review the seven assets and tag before any manual publication. GitHub does not prevent a maintainer from publishing an incomplete draft outside this workflow.

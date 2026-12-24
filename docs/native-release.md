# Native compiler packages

Each native archive includes an offline `AGENTS.md` language reference at its root. Give it to your coding agent or read it alongside `hello.yv`; it covers the syntax, ownership, common library calls, and the supported CLI. The release pipeline compiles and checks the guide against the packaged compiler.

**Do not download GitHub's automatic “Source code” archive for this path.** Look for an asset named `yavo-<version>-linux-x64.tar.gz`, `yavo-<version>-macos-arm64.tar.gz` or `yavo-<version>-windows-x64.zip`. Availability depends on the release. Historical specification tags are not binary releases. This packaging workflow does not assert that any particular tag has been published.

The archive contains the native compiler, installer, `AGENTS.md`, `hello.yv`, `VERSION`, `toolchain.lock`, `LICENSE` and internal `SHA256SUMS`. A detached `.sha256` covers the compressed archive. Verify the archive **before** running anything. These are integrity checks, not signatures. Only use trusted release assets. The installation step uses **the installer inside the verified archive**, with all its files present. The optional [shell bootstrap](../get-yavo.sh) retrieves that archive; it is not a release asset. The bundled installer never rewrites your profile or replaces an existing compiler. The optional bootstrap uses it in a private staging directory, then can activate an upgraded compiler at a recognized existing prefix. The default examples below assume `YAVO_HOME` is unset.

Package identity is the archive's verified `VERSION`: `version`, `commit`,
`host` and the Zig fields. `yavo --version` reports the embedded compiler,
Zig and runtime identity; it does not report the release tag. Tagless
builds remain `snapshot-<12-char SHA>`; trial builds have unverified
commit identity. See the [0.7.0 candidate guide](v0.7.0-compatibility.md)
before migrating from 0.6.0-rc.2.

The examples below use [v0.7.0-rc.3](https://github.com/msly/yavo/releases/tag/v0.7.0-rc.3), a prerelease, not a stable release.

## One-command install: Linux x64 / macOS arm64

Use Bash, POSIX sh, curl, jq, tar with xz support, a SHA-256 utility and standard
shell tools. The bootstrap needs `jq` to parse GitHub release metadata; it does
not install dependencies or run a package manager. With Bash available the
pipeline propagates script download failures:

```sh
# Latest published stable release:
bash -o pipefail -c 'curl -qfsSL --proto "=https" --proto-redir "=https" https://raw.githubusercontent.com/msly/yavo/main/get-yavo.sh | sh'
# Opt into the latest published prerelease:
bash -o pipefail -c 'curl -qfsSL --proto "=https" --proto-redir "=https" https://raw.githubusercontent.com/msly/yavo/main/get-yavo.sh | sh -s -- --prerelease'
```

As of RC3, only prereleases have been published. The default command reports that
no stable release was found and does not install or change anything. Use
`--prerelease` to select the newest published prerelease (by publication time),
or `--version v0.7.0-rc.3` to select that precise release. Channel selection is
explicit on each invocation; keep using the prerelease option if you want to
follow prereleases. A downgrade is refused except for explicit rollback.

To inspect first (or if Bash is unavailable), use a **new empty directory** and
download the script, then review it before running:

```sh
curl -qfsSL --proto '=https' --proto-redir '=https' https://raw.githubusercontent.com/msly/yavo/main/get-yavo.sh -o get-yavo.sh
# Review get-yavo.sh, then run it:
sh get-yavo.sh --prerelease
# Or install an exact published version without following a channel:
sh get-yavo.sh --version v0.7.0-rc.3
```

The URL above tracks the repository's current installer; for an immutable script,
substitute a reviewed **commit containing the script** for `main`. The script
uses the official GitHub releases API (the latest non-prerelease endpoint by
default; the published release list for prereleases). It requires SHA-256 asset
digests from GitHub, verifies the exact detached checksum and archive against
them, checks the expected package members and internal checksums, and validates
the package's VERSION and compiler/toolchain identity. These are integrity
checks, not a publisher signature. Historical supported RC archives remain
pinned. It then runs the bundled installer and Hello in a private stage before
activating the program. No sudo or profile edits. Windows users should follow the
PowerShell steps below.

### If Yavo is already installed

- The selected prefix is `${YAVO_HOME:-$HOME/.yavo}`. A first install requires a
  new or empty actual directory with an existing parent. At that prefix, the
  published Linux/macOS compiler bytes for v0.6.0-rc.1, v0.6.0-rc.2, v0.7.0-rc.2
  and v0.7.0-rc.3 are recognized without running the old compiler, provided their
  pinned Zig executable and lib directory are intact. Later bootstrap-managed
  releases use their locally retained release records. Unknown/manual custom
  builds, modified records, symlinked prefixes or parent directories, unknown
  compiler symlinks, and busy prefixes are refused. Use a trusted parent
  directory not writable by other users. Specify the real prefix explicitly if
  your shell currently selects a sibling installation.
- A successful upgrade keeps the **same** `<prefix>/bin/yavo` path. If that
  path is already on PATH and YAVO_HOME still names that prefix, the next
  invocation runs the new compiler. The bundled installer originally deployed
  only the executable and Zig; the bootstrap now retains each full verified
  package (VERSION, AGENTS.md, lock, example, compiler and checksums) under
  `<prefix>/.get-yavo/releases/<tag>`, with the active compiler linked to its
  matching package. A migrated legacy installation retains its original
  compiler bytes and known identity, not a reconstructed old guide. All pinned
  Zig directories stay in the same prefix. Reuse checks the executable hash and
  lib directory, not every Zig library file. Existing unrelated files are not removed.
- A new compiler is staged, checked and run before a single same-filesystem
  symlink publication replaces the known active path. A lock excludes other
  cooperating bootstrap/manual installers. An already-running process can
  continue using its old executable and Zig; new invocations use the new
  target. This is atomic activation, not a transaction covering arbitrary
  same-user filesystem edits, hostile parent directories, or power-loss
  durability. A failure before activation leaves the old compiler active;
  verified retained packages or toolchains can remain after a late failure.
  After activation, a cleanup or reporting failure does not roll back the new
  compiler; inspect the active path. A stale lock after forced termination is
  refused rather than automatically removed. A same-version invocation queries release metadata but neither
  downloads nor reinstalls that package.
- A `yavo` found elsewhere on PATH is reported, not executed, modified or
  silently selected. For a new prefix, use the printed export lines (below is
  the default). Running a curl pipeline cannot change the parent shell;
  persist these exports yourself only if needed.

```sh
export YAVO_HOME="$HOME/.yavo"
export PATH="$YAVO_HOME/bin:$PATH"
hash -r; command -v yavo
yavo --version
```

To roll back, run the reviewed downloaded bootstrap with the chosen retained
version, for example after upgrading RC2:

```sh
sh get-yavo.sh --rollback v0.7.0-rc.2
yavo --version
yavo run hello.yv
```

Rollback does not access the network. It validates the retained compiler and
matching Zig, then switches the same active path. You can roll forward again
with `--rollback v0.7.0-rc.3` if that complete package is still retained. Keep
the script locally if offline rollback matters. A separately installed version
elsewhere remains independently selectable via the manual side-by-side steps.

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

- The standalone bootstrap is served from repository source, not as an eighth asset. New published releases with the existing native package format and GitHub SHA-256 asset digests require no default-version pin update; review any format changes and preserve the historical legacy identity pins. `python3 -B tools/release/test_get_yavo.py` runs offline controls; prefix with `YAVO_TEST_LIVE_BOOTSTRAP=1` on a supported host to also install verified actual RC2 and RC3, run Hello, upgrade and roll back in private homes. No live release is created or modified by these tests.

- `python3 -B tools/release/test_release.py` tests the packaging contract with synthetic files. No matrix or toolchain build is involved.
- `python3 -B tools/release/package.py` builds a new **snapshot** from the committed C seed in a clean Git checkout. `--tag vX.Y.Z` also accepts a prerelease label such as `v0.7.0-rc.2`; either form requires the exact existing tag ref to resolve to the clean checkout’s HEAD. `--trial <existing-seed-directory>` is deliberately separate: it rechecks the binary, C fixed point and Zig against the existing receipt but sets `commit=unverified` and names the result `trial-<binary-digest-prefix>`. Never treat that as evidence for a current revision.
- The [native workflow](../.github/workflows/native-release.yml) has two modes. Pushes **only** to `release/native-bundles`, or manual runs with both inputs blank (including on tags), produce read-only snapshots, never a release. The combined `snapshot-<full SHA>` Actions artifact contains three archives, three detached checksums and `SHA256SUMS`. The filenames include the short SHA. Unzip the Actions artifact first, then use the matching archive and checksum above.
- Each host builds with `seed.py build --require-current` from this exact checkout. It verifies the bundle, installs in an isolated default home containing spaces, checks that PATH resolves to the installed compiler, refuses overwrite and runs `hello.yv` outside the checkout. The Windows test uses `Expand-Archive`, a temporary `USERPROFILE` and `Get-Command yavo`. An install-only result does not count. This is not a substitute for language validation.
- Draft staging is a separate, explicit manual run. Once the workflow is on the default branch and a reviewed **existing** version tag and an unpublished draft for that tag are available, select the tag as the workflow ref and enter both its exact name and numeric draft ID. For example: `gh workflow run native-release.yml --ref vX.Y.Z -f release_tag=vX.Y.Z -f draft_id=123456`. Do not publish the draft while staging is in progress. A branch dispatch with a version input, a moved tag, or a missing or incorrect draft ID will fail. Tag pushes and publication events do not invoke this workflow.
- All three hosts must pass on that SHA and tag in the same run. Before any upload, assembly verifies the archives, detached and internal checksums, host, version, commit, installer, lock, example and each matching Hello receipt. The job checks the live tag and draft ID, skips only byte-identical assets, refuses unexpected or changed files, and rechecks the seven remote SHA-256 digests. Uploads are **not atomic**. Leave a partial draft unpublished; inspect errors and never silently replace assets. Rebuilds may differ byte-for-byte, in which case use a clean draft after review.
- No code here creates a tag or release, edits a published version, or publishes the draft. After a green staging run, independently review the seven assets and tag before any manual publication. GitHub does not prevent a maintainer from publishing an incomplete draft outside this workflow.

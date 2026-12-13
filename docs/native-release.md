# Native compiler packages

**Do not download GitHub's automatic “Source code” archive for this path.** Look for an asset named `yavo-<version>-linux-x64.tar.gz`, `yavo-<version>-macos-arm64.tar.gz` or `yavo-<version>-windows-x64.zip`. Availability depends on the release. Historical specification tags are not binary releases. This packaging workflow does not assert that any particular tag has been published.

The archive contains the native compiler, installer, `hello.yv`, `VERSION`, `toolchain.lock`, `LICENSE` and internal `SHA256SUMS`. A detached `.sha256` covers the compressed archive. Verify the archive **before** running anything. These are integrity checks, not signatures. Only use trusted release assets. The separately downloadable installer is the same file as in the bundle and must run **with** the other extracted files.

## Linux x64 / macOS arm64

Example names below are placeholders; substitute your downloaded version. Use `shasum -a 256 -c` instead of `sha256sum -c` on macOS. On Linux, tar with xz support, curl, a SHA-256 utility and standard shell tools suffice.

```sh
name=yavo-vX.Y.Z-linux-x64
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
$name = 'yavo-vX.Y.Z-windows-x64'
$hash = (Get-Content -Raw "$name.zip.sha256").Substring(0,64)
if ((Get-FileHash "$name.zip" -Algorithm SHA256).Hash -ne $hash) { throw 'Bad archive' }
Expand-Archive -LiteralPath "$name.zip" -DestinationPath .
Set-Location $name
.\yavo.exe check hello.yv
.\install.ps1
$env:Path = "$env:USERPROFILE\.yavo\bin;$env:Path"
yavo run hello.yv
```

To persist, add the Path line to your own PowerShell profile. For a separate version set `$env:YAVO_HOME = "$env:USERPROFILE\.yavo-vX.Y.Z"` before installation and use `$env:Path = "$env:YAVO_HOME\bin;$env:Path"` instead. Persist both lines only after testing. Revert them to switch back. For offline setup, set `$env:YAVO_ZIG_ARCHIVE` to the full path of the original pinned ZIP.

## Maintainers

- `python3 -B tools/release/test_release.py` tests the packaging contract with synthetic files. No matrix or toolchain build is involved.
- `python3 -B tools/release/package.py` builds a new **snapshot** from the committed C seed in a clean Git checkout. `--tag vX.Y.Z` requires the ref to resolve to HEAD. `--trial <existing-seed-directory>` is deliberately separate: it rechecks the binary, C fixed point and Zig against the existing receipt but sets `commit=unverified` and names the result `trial-<binary-digest-prefix>`. Never treat that as evidence for a current revision.
- The [native workflow](../.github/workflows/native-release.yml) runs only on manual dispatch or a newly published version release. Manual dispatch only creates Actions artifacts, even when invoked on a tag. No pull request, normal push or tag push starts this workflow.
- Each native host builds with `seed.py build --require-current`, verifies the bundle, installs in a private home and runs `hello.yv` outside the checkout. An install-only result cannot qualify. These checks are separate from the language validation workflow.
- Publication requires three matching host receipts from this run with the same release tag, commit and archive hashes. The job rechecks the published release ID and current tag SHA, then uploads archives, checksums and installers **without** replacing files or creating a release or tag. Publication requires a release permitting asset uploads; GitHub asset uploads are not atomic. On upload failure inspect existing assets first, never replace a consumed release silently.

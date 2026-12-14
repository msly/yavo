# Yavo v0.6.0-rc.1 · Native compiler preview

This is a preview for building small command-line tools, not a v1 stability guarantee. Source revision: [582d01d](https://github.com/msly/yavo/commit/582d01de19b240d69ee878012bbae0cbb7e10ce4).

Choose the archive for your machine, **not** GitHub's automatic source archive. Download its matching `.sha256` file and verify it before extracting.

- Linux x86-64: `yavo-v0.6.0-rc.1-linux-x64.tar.gz`
- macOS Apple silicon: `yavo-v0.6.0-rc.1-macos-arm64.tar.gz`
- Windows x86-64: `yavo-v0.6.0-rc.1-windows-x64.zip`

From the **extracted directory**, check the bundled example and run the included installer:

**Linux / macOS**
```sh
./yavo check hello.yv
sh install.sh
export PATH="$HOME/.yavo/bin:$PATH"
yavo run hello.yv
```

**Windows PowerShell**
```powershell
.\yavo.exe check hello.yv
.\install.ps1
$env:Path = "$env:USERPROFILE\.yavo\bin;$env:Path"
yavo run hello.yv
```

Expected output: `Hello, Yavo!`. These commands assume `YAVO_HOME` is unset. For `build` and `run`, the installer reuses or downloads the pinned Zig 0.17.1 toolchain. It does not require Rust, Python or Git. If using a nondefault directory, set both `YAVO_HOME` and its `bin` path in future shells. An existing installation is not overwritten.

[Checksums, installation, Hello example, offline setup and rollback](https://github.com/msly/yavo/blob/582d01de19b240d69ee878012bbae0cbb7e10ce4/docs/native-release.md)

[Full release validation](https://github.com/msly/yavo/actions/runs/49208197713) · [Native package checks](https://github.com/msly/yavo/actions/runs/49208201199)

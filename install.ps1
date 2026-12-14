# Run inside the extracted, verified native Windows x64 release bundle.
[CmdletBinding()] param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -or
    ($env:PROCESSOR_ARCHITEW6432 -and $env:PROCESSOR_ARCHITEW6432 -ne 'AMD64')) {
    throw 'Expected native Windows x64 PowerShell.'
}
function Digest([string]$path) { (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() }
$sums = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'SHA256SUMS') -Encoding UTF8
foreach ($file in @('yavo.exe', 'install.ps1', 'hello.yv', 'VERSION', 'toolchain.lock', 'LICENSE', 'AGENTS.md')) {
    $path = Join-Path $PSScriptRoot $file
    $want = @($sums | Where-Object { $_ -cmatch ('^[0-9a-f]{64}  ' + [regex]::Escape($file) + '$') })
    if ($want.Count -ne 1 -or (Digest $path) -cne $want[0].Substring(0,64)) { throw "Checksum mismatch: $file" }
}
$meta = ConvertFrom-StringData -StringData (Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'VERSION'))
if ($meta.format -cne 'yavo-native-1' -or $meta.host -cne 'x86_64-windows') { throw 'Wrong package architecture.' }
$lock = Get-Content -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'toolchain.lock')
$pin = @($lock | Where-Object { $_ -cmatch '^x86_64-windows = ' })
$version = $meta.zig_version
if ($version -cnotmatch '^\d+\.\d+\.\d+$' -or $lock -cnotcontains "zig_version = $version" -or
    $pin.Count -ne 1 -or $pin[0] -cnotmatch '^x86_64-windows = (\S+) ([0-9a-f]{64})$') { throw 'Invalid Zig lock.' }
$url = $Matches[1]
$archiveHash = $Matches[2]
$toolName = "zig-x86_64-windows-$version"
if ($url -cne "https://ziglang.org/download/$version/$toolName.zip") { throw 'Invalid Zig source.' }
$prefix = if ($env:YAVO_HOME) { $env:YAVO_HOME } else { Join-Path $env:USERPROFILE '.yavo' }
if ($prefix -notmatch '^[A-Za-z]:[\\/]') { throw 'YAVO_HOME must be an absolute local path.' }
$bin = Join-Path $prefix 'bin'
$out = Join-Path $bin 'yavo.exe'
$tools = Join-Path $prefix 'toolchains'
$tool = Join-Path $tools $toolName
if (Test-Path -LiteralPath $out) { throw 'Refusing to overwrite yavo; use a new YAVO_HOME.' }
function Check-Zig([string]$directory) {
    $exe = Join-Path $directory 'zig.exe'
    if (!(Test-Path -LiteralPath (Join-Path $directory 'lib') -PathType Container) -or
        (Digest $exe) -cne $meta.zig_binary_sha256) { throw 'Invalid Zig installation.' }
    $actual = & $exe version
    if ($LASTEXITCODE -ne 0 -or $actual -cne $version) { throw 'Zig version mismatch.' }
}
$null = [IO.Directory]::CreateDirectory($bin)
$null = [IO.Directory]::CreateDirectory($tools)
$stage = Join-Path $prefix ('.install-' + [Guid]::NewGuid().ToString('N').Substring(0,10))
$null = New-Item -ItemType Directory -Path $stage
try {
    $compiler = Join-Path $stage 'yavo.exe'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'yavo.exe') -Destination $compiler
    & $compiler check (Join-Path $PSScriptRoot 'hello.yv')
    if ($LASTEXITCODE -ne 0) { throw 'Yavo frontend check failed.' }
    if (Test-Path -LiteralPath $tool) { Check-Zig $tool }
    else {
        $archive = $env:YAVO_ZIG_ARCHIVE
        if (!$archive) {
            $archive = Join-Path $stage 'zig.zip'
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive
        }
        if ((Digest $archive) -cne $archiveHash) { throw 'Zig archive checksum mismatch.' }
        & tar.exe -xf $archive -C $stage
        if ($LASTEXITCODE -ne 0) { throw 'Unable to extract locked Zig.' }
        $prepared = Join-Path $stage $toolName
        Check-Zig $prepared
        [IO.Directory]::Move($prepared, $tool)
    }
    & $compiler toolchain status
    if ($LASTEXITCODE -ne 0) { throw 'Toolchain check failed.' }
    [IO.File]::Move($compiler, $out)
    Write-Output "Installed Yavo $($meta.version) (x86_64-windows) at $out"
    Write-Output "Add $bin to PATH."
    if ($env:YAVO_HOME) { Write-Output "In new shells, also set YAVO_HOME to $prefix before updating PATH." }
} finally {
    Remove-Item -LiteralPath $stage -Recurse -Force
}

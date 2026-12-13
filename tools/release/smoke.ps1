[CmdletBinding()] param([Parameter(Mandatory=$true)][string]$Archive)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Archive = (Resolve-Path -LiteralPath $Archive).Path
$expected = (Get-Content -Raw -LiteralPath "$Archive.sha256").Substring(0,64)
if ((Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash -ne $expected) { throw 'Bad outer SHA256' }
$work = Join-Path ([IO.Path]::GetTempPath()) ('yv-' + [Guid]::NewGuid().ToString('N').Substring(0,8))
$null = New-Item -ItemType Directory -Path $work
$oldHome = $env:YAVO_HOME
$oldArchive = $env:YAVO_ZIG_ARCHIVE
Push-Location -LiteralPath $work
try {
    & tar.exe -xf $Archive -C $work
    if ($LASTEXITCODE -ne 0) { throw 'Archive extraction failed.' }
    $folder = Join-Path $work ([IO.Path]::GetFileNameWithoutExtension($Archive))
    $env:YAVO_HOME = Join-Path $work 'private home'
    $env:YAVO_ZIG_ARCHIVE = $null
    $install = Join-Path $folder 'install.ps1'
    & $install
    $installed = Join-Path $env:YAVO_HOME 'bin\yavo.exe'
    $initial = (Get-FileHash -LiteralPath $installed).Hash
    try { & $install; throw 'Second install was accepted.' }
    catch { if ($_.Exception.Message -notlike 'Refusing to overwrite*') { throw } }
    if ($initial -ne (Get-FileHash -LiteralPath $installed).Hash) { throw 'Changed existing installation.' }
    Copy-Item -LiteralPath (Join-Path $folder 'hello.yv') -Destination 'hello.yv'
    $out = & $installed run hello.yv
    if ($LASTEXITCODE -ne 0 -or @($out).Count -ne 1 -or $out -cne 'Hello, Yavo!') { throw 'Hello failed.' }
    Write-Output $out
} finally {
    Pop-Location
    $env:YAVO_HOME = $oldHome
    $env:YAVO_ZIG_ARCHIVE = $oldArchive
    Remove-Item -LiteralPath $work -Recurse -Force
}

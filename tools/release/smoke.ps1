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
$oldProfile = $env:USERPROFILE
$oldPath = $env:Path
Push-Location -LiteralPath $work
try {
    Expand-Archive -LiteralPath $Archive -DestinationPath $work
    $folder = Join-Path $work ([IO.Path]::GetFileNameWithoutExtension($Archive))
    $env:USERPROFILE = Join-Path $work 'new user'
    $null = New-Item -ItemType Directory -Path $env:USERPROFILE
    $env:YAVO_HOME = $null
    $env:YAVO_ZIG_ARCHIVE = $null
    $binary = Join-Path $folder 'yavo.exe'
    & $binary check (Join-Path $folder 'hello.yv')
    if ($LASTEXITCODE -ne 0) { throw 'Bundled compiler check failed.' }
    $install = Join-Path $folder 'install.ps1'
    & $install
    $bin = Join-Path $env:USERPROFILE '.yavo\bin'
    $installed = Join-Path $bin 'yavo.exe'
    $initial = (Get-FileHash -LiteralPath $binary).Hash
    if ($initial -ne (Get-FileHash -LiteralPath $installed).Hash) { throw 'Installed compiler differs.' }
    try { & $install; throw 'Second install was accepted.' }
    catch { if ($_.Exception.Message -notlike 'Refusing to overwrite*') { throw } }
    if ($initial -ne (Get-FileHash -LiteralPath $installed).Hash) { throw 'Changed existing installation.' }
    $env:Path = "$bin;$env:Path"
    $resolved = Get-Command yavo -ErrorAction Stop
    if ($resolved.CommandType -ne 'Application' -or $resolved.Source -ine $installed) {
        throw 'PATH did not select the installed compiler.'
    }
    Copy-Item -LiteralPath (Join-Path $folder 'hello.yv') -Destination 'hello.yv'
    $out = & yavo run hello.yv
    if ($LASTEXITCODE -ne 0 -or @($out).Count -ne 1 -or $out -cne 'Hello, Yavo!') { throw 'Hello failed.' }
    Write-Output $out
} finally {
    Pop-Location
    $env:Path = $oldPath
    $env:USERPROFILE = $oldProfile
    $env:YAVO_HOME = $oldHome
    $env:YAVO_ZIG_ARCHIVE = $oldArchive
    Remove-Item -LiteralPath $work -Recurse -Force
}

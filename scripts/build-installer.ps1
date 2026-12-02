param(
    [string]$Version = "0.2.0",
    [switch]$SkipPyInstaller
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $ExePath = Join-Path $Root "dist\EclipsePlayer\EclipsePlayer.exe"
    if (-not $SkipPyInstaller -or -not (Test-Path -LiteralPath $ExePath)) {
        & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "build-exe.ps1")
        if ($LASTEXITCODE -ne 0) {
            throw "build-exe.ps1 failed with exit code $LASTEXITCODE."
        }
    }

    $IsccCandidates = @(
        (Get-Command iscc.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    ) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }

    $Iscc = $IsccCandidates | Select-Object -First 1
    if (-not $Iscc) {
        throw "Inno Setup 6 (ISCC.exe) was not found. Install via: winget install JRSoftware.InnoSetup"
    }

    $IssPath = Join-Path $Root "packaging\EclipsePlayer.iss"
    Write-Host "Compiling Windows installer with $Iscc (v$Version)..."
    & $Iscc "/DAppVersion=$Version" $IssPath
    if ($LASTEXITCODE -ne 0) {
        throw "ISCC.exe failed with exit code $LASTEXITCODE."
    }

    $SetupExe = Join-Path $Root "dist\installer\EclipsePlayer-$Version-win64-setup.exe"
    if (-not (Test-Path -LiteralPath $SetupExe)) {
        throw "Expected installer not found at $SetupExe"
    }

    $SizeMB = [math]::Round(((Get-Item -LiteralPath $SetupExe).Length / 1MB), 1)
    $Sha256 = (Get-FileHash -LiteralPath $SetupExe -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Host "Built installer: $SetupExe ($SizeMB MB)"
    Write-Host "SHA-256: $Sha256"
} finally {
    Pop-Location
}

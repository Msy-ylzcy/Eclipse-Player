param(
    [switch]$RegisterOpenWith
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $LibMpv = Join-Path $Root "vendor\mpv\libmpv-2.dll"
    if (-not (Test-Path -LiteralPath $LibMpv)) {
        throw "Missing $LibMpv. Run .\scripts\get-libmpv.ps1 first."
    }

    Write-Host "Generating application icon..."
    & python .\scripts\generate-icon.py
    if ($LASTEXITCODE -ne 0) {
        throw "Icon generation failed with exit code $LASTEXITCODE."
    }

    Write-Host "Building standalone EclipsePlayer.exe via PyInstaller..."
    & python -m PyInstaller --clean --noconfirm .\EclipsePlayer.spec
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller build failed with exit code $LASTEXITCODE."
    }

    $ExePath = Join-Path $Root "dist\EclipsePlayer\EclipsePlayer.exe"
    if (-not (Test-Path -LiteralPath $ExePath)) {
        throw "Build succeeded but $ExePath was not found."
    }

    $SizeMB = [math]::Round(((Get-ChildItem -LiteralPath (Split-Path $ExePath) -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1MB), 1)
    Write-Host "Built: $ExePath (bundle size: $SizeMB MB)"

    if ($RegisterOpenWith) {
        & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "register-open-with.ps1") -ExePath $ExePath
    }
} finally {
    Pop-Location
}

param(
    [string]$ExePath = "",
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

if (-not $ExePath) {
    $ExePath = Join-Path $Root "dist\EclipsePlayer\EclipsePlayer.exe"
}

$Extensions = @(
    ".mp4", ".mkv", ".avi", ".mov", ".flv", ".webm", ".ts", ".m4v",
    ".wmv", ".rmvb", ".mpg", ".mpeg", ".3gp",
    ".mp3", ".flac", ".wav", ".m4a", ".ogg", ".opus"
)

$ProgId = "EclipsePlayer.Media"
$AppKey = "HKCU:\Software\Classes\Applications\EclipsePlayer.exe"
$ProgIdKey = "HKCU:\Software\Classes\$ProgId"
$CapKey = "HKCU:\Software\EclipsePlayer"
$RegAppsKey = "HKCU:\Software\RegisteredApplications"

function Notify-ShellAssociationChanged {
    Add-Type -Namespace Win32 -Name ShellNotify -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("shell32.dll", CharSet = System.Runtime.InteropServices.CharSet.Auto, SetLastError = true)]
public static extern void SHChangeNotify(uint wEventId, uint uFlags, System.IntPtr dwItem1, System.IntPtr dwItem2);
"@ -ErrorAction SilentlyContinue
    try {
        [Win32.ShellNotify]::SHChangeNotify(0x08000000, 0x0000, [System.IntPtr]::Zero, [System.IntPtr]::Zero)
    } catch {}
}

if ($Uninstall) {
    foreach ($key in @($AppKey, $ProgIdKey, $CapKey)) {
        if (Test-Path -LiteralPath $key) {
            Remove-Item -LiteralPath $key -Recurse -Force
        }
    }
    if (Test-Path -LiteralPath $RegAppsKey) {
        Remove-ItemProperty -Path $RegAppsKey -Name "EclipsePlayer" -ErrorAction SilentlyContinue
    }
    foreach ($ext in $Extensions) {
        $openWith = "HKCU:\Software\Classes\$ext\OpenWithProgids"
        if (Test-Path -LiteralPath $openWith) {
            Remove-ItemProperty -Path $openWith -Name $ProgId -ErrorAction SilentlyContinue
        }
        $sysAssoc = "HKCU:\Software\Classes\SystemFileAssociations\$ext\OpenWithList\EclipsePlayer.exe"
        if (Test-Path -LiteralPath $sysAssoc) {
            Remove-Item -LiteralPath $sysAssoc -Recurse -Force
        }
    }
    Notify-ShellAssociationChanged
    Write-Host "Removed Eclipse Player from Windows 'Open with' menu."
    exit 0
}

$ResolvedExe = (Resolve-Path -LiteralPath $ExePath).Path
if (-not (Test-Path -LiteralPath $ResolvedExe -PathType Leaf)) {
    throw "EclipsePlayer.exe not found at $ExePath. Build it first via .\scripts\build-exe.ps1."
}

$Command = "`"$ResolvedExe`" `"%1`""
$Icon = "`"$ResolvedExe`",0"

# 1. Applications\EclipsePlayer.exe
New-Item -Path "$AppKey\shell\open\command" -Force | Out-Null
New-Item -Path "$AppKey\DefaultIcon" -Force | Out-Null
New-Item -Path "$AppKey\SupportedTypes" -Force | Out-Null
Set-ItemProperty -Path $AppKey -Name "FriendlyAppName" -Value "Eclipse Player"
Set-ItemProperty -Path "$AppKey\DefaultIcon" -Name "(Default)" -Value $Icon
Set-ItemProperty -Path "$AppKey\shell\open" -Name "FriendlyAppName" -Value "Eclipse Player"
Set-ItemProperty -Path "$AppKey\shell\open\command" -Name "(Default)" -Value $Command

# 2. ProgID EclipsePlayer.Media
New-Item -Path "$ProgIdKey\shell\open\command" -Force | Out-Null
New-Item -Path "$ProgIdKey\DefaultIcon" -Force | Out-Null
Set-ItemProperty -Path $ProgIdKey -Name "(Default)" -Value "Eclipse Player 媒体文件"
Set-ItemProperty -Path "$ProgIdKey\DefaultIcon" -Name "(Default)" -Value $Icon
Set-ItemProperty -Path "$ProgIdKey\shell\open\command" -Name "(Default)" -Value $Command

# 3. Default Apps Capabilities
New-Item -Path "$CapKey\Capabilities\FileAssociations" -Force | Out-Null
Set-ItemProperty -Path "$CapKey\Capabilities" -Name "ApplicationName" -Value "Eclipse Player"
Set-ItemProperty -Path "$CapKey\Capabilities" -Name "ApplicationDescription" -Value "Lightweight local Windows video player powered by libmpv."
New-Item -Path $RegAppsKey -Force | Out-Null
Set-ItemProperty -Path $RegAppsKey -Name "EclipsePlayer" -Value "Software\EclipsePlayer\Capabilities"

# 4. Register extensions in OpenWithProgids / SupportedTypes (without stealing existing defaults)
foreach ($ext in $Extensions) {
    Set-ItemProperty -Path "$AppKey\SupportedTypes" -Name $ext -Value ""
    Set-ItemProperty -Path "$CapKey\Capabilities\FileAssociations" -Name $ext -Value $ProgId

    $openWith = "HKCU:\Software\Classes\$ext\OpenWithProgids"
    New-Item -Path $openWith -Force | Out-Null
    Set-ItemProperty -Path $openWith -Name $ProgId -Value ""

    $sysAssoc = "HKCU:\Software\Classes\SystemFileAssociations\$ext\OpenWithList\EclipsePlayer.exe"
    New-Item -Path $sysAssoc -Force | Out-Null
}

Notify-ShellAssociationChanged
Write-Host "Registered 'Eclipse Player' in Windows 'Open with' menu -> $ResolvedExe"
Write-Host "Tip: Right-click any video -> 打开方式 -> Eclipse Player (run with -Uninstall to remove)."

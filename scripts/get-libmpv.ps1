param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$maximumBytes = 190MB
$projectRoot = Split-Path -Parent $PSScriptRoot
$destination = Join-Path $projectRoot "vendor\mpv"
$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ("eclipse-mpv-" + [guid]::NewGuid().ToString("N"))
$archivePath = Join-Path $tempRoot "mpv-dev.7z"
$extractPath = Join-Path $tempRoot "extract"
$stagingPath = Join-Path $tempRoot "staged"
$previousPath = Join-Path $tempRoot "previous"

if ((Test-Path (Join-Path $destination "libmpv-2.dll")) -and -not $Force) {
    Write-Host "libmpv-2.dll already exists at $destination"
    exit 0
}

New-Item -ItemType Directory -Path $tempRoot, $extractPath -Force | Out-Null
try {
    $feedItems = Invoke-RestMethod -Uri "https://sourceforge.net/projects/mpv-player-windows/rss?path=/libmpv"
    $assetItem = $feedItems |
        Where-Object { ([string]$_.link) -match "/mpv-dev-x86_64-\d{8}-git-[0-9a-f]+\.7z/download" } |
        Select-Object -First 1
    $asset = [string]$assetItem.link
    if (-not $asset) {
        throw "Could not find a standard x86_64 libmpv development archive in the upstream feed."
    }
    $expectedMd5 = [string]$assetItem.content.InnerText
    $expectedSize = [long]$assetItem.content.filesize
    $archiveUri = $asset -replace "/download$", ""
    Write-Host "Downloading $archiveUri"
    if (-not $expectedMd5 -or -not $expectedSize) {
        throw "The upstream feed did not provide the expected file size and MD5."
    }
    Add-Type -AssemblyName System.Net.Http
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $true
    $client = [System.Net.Http.HttpClient]::new($handler)
    try {
        $response = $client.GetAsync($archiveUri, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
        [void]$response.EnsureSuccessStatusCode()
        if ($response.Content.Headers.ContentLength -gt $maximumBytes) {
            throw "Archive exceeds the 190 MiB download limit."
        }
        $inputStream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
        $outputStream = [IO.File]::Create($archivePath)
        try {
            $buffer = New-Object byte[] 65536
            [long]$total = 0
            while (($read = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                $total += $read
                if ($total -gt $maximumBytes) {
                    throw "Archive exceeded the 190 MiB download limit."
                }
                $outputStream.Write($buffer, 0, $read)
            }
        }
        finally {
            $outputStream.Dispose()
            $inputStream.Dispose()
        }
    }
    finally {
        $client.Dispose()
        $handler.Dispose()
    }

    $actualMd5 = (Get-FileHash -LiteralPath $archivePath -Algorithm MD5).Hash.ToLowerInvariant()
    if ($expectedMd5 -and $actualMd5 -ne $expectedMd5.ToLowerInvariant()) {
        throw "Archive MD5 does not match the upstream feed."
    }
    if ($expectedSize -and (Get-Item -LiteralPath $archivePath).Length -ne $expectedSize) {
        throw "Archive size does not match the upstream feed."
    }
    $hash = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Host "SHA-256: $hash"

    $tar = Get-Command tar.exe -ErrorAction SilentlyContinue
    if (-not $tar) {
        throw "Windows tar.exe (bsdtar) is required to unpack the 7z archive."
    }
    & $tar.Source -xf $archivePath -C $extractPath
    if ($LASTEXITCODE -ne 0) {
        throw "tar.exe failed to extract the archive. No SDK was installed."
    }

    $dll = Get-ChildItem -LiteralPath $extractPath -Filter "libmpv-2.dll" -File -Recurse |
        Select-Object -First 1
    if (-not $dll) {
        throw "The archive did not contain libmpv-2.dll."
    }

    New-Item -ItemType Directory -Path $stagingPath -Force | Out-Null
    Get-ChildItem -LiteralPath $dll.Directory.FullName -Filter "*.dll" -File |
        Copy-Item -Destination $stagingPath -Force
    $stagedLibrary = Join-Path $stagingPath "libmpv-2.dll"
    if (-not (Test-Path $stagedLibrary)) {
        throw "Installation validation failed: $stagedLibrary is missing."
    }
    Set-Content -LiteralPath (Join-Path $stagingPath "build-info.txt") -Encoding ascii -Value @(
        "Source: $archiveUri"
        "Archive SHA-256: $hash"
        "Installed: $(Get-Date -Format o)"
    )
    $hadPreviousInstall = Test-Path $destination
    if ($hadPreviousInstall) {
        Move-Item -LiteralPath $destination -Destination $previousPath
    }
    try {
        Move-Item -LiteralPath $stagingPath -Destination $destination
    }
    catch {
        if ($hadPreviousInstall -and (Test-Path $previousPath)) {
            Move-Item -LiteralPath $previousPath -Destination $destination
        }
        throw
    }
    Write-Host "Installed libmpv and adjacent runtime files to $destination"
}
finally {
    if (Test-Path $tempRoot) {
        Remove-Item -LiteralPath $tempRoot -Recurse -Force
    }
}

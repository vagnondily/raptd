$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$packageRoot = Join-Path $root 'packages'

function Write-Utf8NoBom([string]$Path, [string]$Content) {
    [System.IO.File]::WriteAllText($Path, $Content, [System.Text.UTF8Encoding]::new($false))
}

function New-AddonZip([string]$AddonId, [string]$Version, [string[]]$Files) {
    $stage = Join-Path ([System.IO.Path]::GetTempPath()) ("vstreamflow-" + [guid]::NewGuid().ToString('N'))
    $addonStage = Join-Path $stage $AddonId
    New-Item -ItemType Directory -Force -Path $addonStage | Out-Null
    foreach ($file in $Files) {
        $source = Join-Path $root $file
        $destination = Join-Path $addonStage $file
        if (Test-Path -LiteralPath $source -PathType Container) {
            if ((Split-Path -Leaf $source) -eq $AddonId) {
                Get-ChildItem -LiteralPath $source -Force | Copy-Item -Destination $addonStage -Recurse -Force
            } else {
                Copy-Item -LiteralPath $source -Destination $addonStage -Recurse -Force
            }
        } else {
            $destinationDirectory = Split-Path -Parent $destination
            New-Item -ItemType Directory -Force -Path $destinationDirectory | Out-Null
            Copy-Item -LiteralPath $source -Destination $destination -Force
        }
    }
    $targetDirectory = Join-Path $packageRoot $AddonId
    New-Item -ItemType Directory -Force -Path $targetDirectory | Out-Null
    $zipPath = Join-Path $targetDirectory ("{0}-{1}.zip" -f $AddonId, $Version)
    Get-ChildItem -LiteralPath $targetDirectory -Filter ("{0}-*.zip" -f $AddonId) -File | Remove-Item -Force
    Compress-Archive -Path $addonStage -DestinationPath $zipPath -CompressionLevel Optimal
    Remove-Item -LiteralPath $stage -Recurse -Force
    return $zipPath
}

$skinManifest = [xml](Get-Content -LiteralPath (Join-Path $root 'addon.xml') -Raw)
$skinVersion = $skinManifest.addon.version
New-AddonZip 'skin.vstreamflow' $skinVersion @('addon.xml', '1080i', 'media', 'resources') | Out-Null

$repoManifest = [xml](Get-Content -LiteralPath (Join-Path $root 'repository.vstreamflow\addon.xml') -Raw)
$repoVersion = $repoManifest.addon.version
New-AddonZip 'repository.vstreamflow' $repoVersion @('repository.vstreamflow') | Out-Null
Get-ChildItem -LiteralPath $root -Filter 'repository.vstreamflow-*.zip' -File | Remove-Item -Force
Copy-Item -LiteralPath (Join-Path $packageRoot ("repository.vstreamflow\repository.vstreamflow-{0}.zip" -f $repoVersion)) -Destination (Join-Path $root ("repository.vstreamflow-{0}.zip" -f $repoVersion)) -Force

$setupManifest = [xml](Get-Content -LiteralPath (Join-Path $root 'script.vstreamflow.setup\addon.xml') -Raw)
$setupVersion = $setupManifest.addon.version
New-AddonZip 'script.vstreamflow.setup' $setupVersion @('script.vstreamflow.setup') | Out-Null

$skinEntry = (Get-Content -LiteralPath (Join-Path $root 'addon.xml') -Raw).Trim() -replace '^<\?xml[^>]*\?>\s*', ''
$setupEntry = (Get-Content -LiteralPath (Join-Path $root 'script.vstreamflow.setup\addon.xml') -Raw).Trim() -replace '^<\?xml[^>]*\?>\s*', ''
$addonsXml = "<?xml version=`"1.0`" encoding=`"UTF-8`"?>`n<addons>`n$skinEntry`n$setupEntry`n</addons>`n"
$addonsPath = Join-Path $root 'addons.xml'
Write-Utf8NoBom $addonsPath $addonsXml
$md5Provider = [System.Security.Cryptography.MD5]::Create()
$md5 = $md5Provider.ComputeHash([System.IO.File]::ReadAllBytes($addonsPath))
$md5Provider.Dispose()
$checksum = ([System.BitConverter]::ToString($md5)).Replace('-', '').ToLowerInvariant()
Write-Utf8NoBom (Join-Path $root 'addons.xml.md5') ($checksum + "`n")

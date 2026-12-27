param(
    [Parameter(Mandatory = $true)][int]$WaitPid,
    [Parameter(Mandatory = $true)][string]$StageDir,
    [Parameter(Mandatory = $true)][string]$TargetDir,
    [string]$ExeName = "KanaRoll.exe"
)

$ErrorActionPreference = "Stop"

if ($ExeName -ne "KanaRoll.exe") {
    exit 2
}

function Test-NoReparseAncestors {
    param([string]$PathToCheck)
    $current = [System.IO.Path]::GetFullPath($PathToCheck)
    while ($current.Length -gt 3) {
        if (Test-Path -LiteralPath $current) {
            $attrs = [System.IO.File]::GetAttributes($current)
            if (($attrs -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                return $false
            }
        }
        $parent = [System.IO.Path]::GetDirectoryName($current)
        if (-not $parent -or $parent -eq $current) { break }
        $current = $parent
    }
    return $true
}

function Test-TreeHasReparsePoint {
    param([string]$RootPath)
    if (-not (Test-Path -LiteralPath $RootPath)) {
        return $false
    }
    $rootAttrs = [System.IO.File]::GetAttributes($RootPath)
    if (($rootAttrs -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        return $true
    }
    if (($rootAttrs -band [System.IO.FileAttributes]::Directory) -ne 0) {
        $children = Get-ChildItem -LiteralPath $RootPath -Recurse -Force -ErrorAction SilentlyContinue
        foreach ($entry in $children) {
            if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                return $true
            }
        }
    }
    return $false
}

if (-not (Test-Path -LiteralPath $StageDir) -or -not (Test-Path -LiteralPath $TargetDir)) {
    exit 1
}

$fullStage = [System.IO.Path]::GetFullPath($StageDir).TrimEnd('\')
$fullTarget = [System.IO.Path]::GetFullPath($TargetDir).TrimEnd('\')
$allowedPrefix = ($fullTarget + "\.updates\").ToLowerInvariant()
if (-not $fullStage.ToLowerInvariant().StartsWith($allowedPrefix)) {
    exit 3
}

if (-not (Test-NoReparseAncestors $fullStage) -or -not (Test-NoReparseAncestors $fullTarget)) {
    exit 4
}

# Verify portable distribution invariants (must contain KanaRoll.exe and must NOT contain installed.json)
if (-not (Test-Path -LiteralPath (Join-Path $fullTarget "KanaRoll.exe")) -or
    (Test-Path -LiteralPath (Join-Path $fullTarget "installed.json"))) {
    exit 5
}

# Wait up to 25 seconds for KanaRoll to exit and release file locks cleanly
for ($i = 0; $i -lt 100; $i++) {
    if (-not (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 250
}

# Never overwrite if the old process is still holding file locks
if (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue) {
    exit 6
}

if (Test-TreeHasReparsePoint $fullStage) {
    exit 7
}

$protected = @("data", ".updates", "installed.json")
$items = Get-ChildItem -LiteralPath $fullStage -Force | Where-Object {
    $protected -notcontains $_.Name.ToLowerInvariant()
}

# Pre-audit every destination entry against Windows PowerShell 5.1 reparse/junction traversal
foreach ($item in $items) {
    $dest = Join-Path $fullTarget $item.Name
    if (Test-TreeHasReparsePoint $dest) {
        exit 7
    }
}

$backupSuffix = ".kanaroll-old-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8)
$swapped = New-Object System.Collections.ArrayList

try {
    foreach ($item in $items) {
        $dest = Join-Path $fullTarget $item.Name
        $backup = $null
        if (Test-Path -LiteralPath $dest) {
            $backup = $dest + $backupSuffix
            Move-Item -LiteralPath $dest -Destination $backup -Force
        }
        $null = $swapped.Add(@{ Dest = $dest; Backup = $backup })
        if ($item.PSIsContainer) {
            Copy-Item -LiteralPath $item.FullName -Destination $dest -Recurse -Force
        } else {
            Copy-Item -LiteralPath $item.FullName -Destination $dest -Force
        }
    }

    # All files replaced cleanly -> remove backups
    foreach ($rec in $swapped) {
        if ($rec.Backup -and (Test-Path -LiteralPath $rec.Backup)) {
            Remove-Item -LiteralPath $rec.Backup -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
} catch {
    # Roll back every replaced item to preserve a working portable installation
    for ($idx = $swapped.Count - 1; $idx -ge 0; $idx--) {
        $rec = $swapped[$idx]
        if (Test-Path -LiteralPath $rec.Dest) {
            Remove-Item -LiteralPath $rec.Dest -Recurse -Force -ErrorAction SilentlyContinue
        }
        if ($rec.Backup -and (Test-Path -LiteralPath $rec.Backup)) {
            Move-Item -LiteralPath $rec.Backup -Destination $rec.Dest -Force -ErrorAction SilentlyContinue
        }
    }
    exit 8
}

# Clean up staging directory and downloaded update archives
Remove-Item -LiteralPath $fullStage -Recurse -Force -ErrorAction SilentlyContinue
$updatesRoot = Join-Path $fullTarget ".updates"
if (Test-Path -LiteralPath $updatesRoot) {
    Get-ChildItem -LiteralPath $updatesRoot -Filter "KanaRoll-*.zip" -File -ErrorAction SilentlyContinue |
        Remove-Item -Force -ErrorAction SilentlyContinue
}

# Relaunch updated KanaRoll
$exePath = Join-Path $fullTarget $ExeName
if (Test-Path -LiteralPath $exePath) {
    Start-Process -FilePath $exePath -WorkingDirectory $fullTarget
}

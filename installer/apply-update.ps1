# Unified Utatan Windows auto-update helper (installed + portable), aligned with OnKyou architecture.
$ErrorActionPreference = "Stop"

$mode = $env:UTATAN_UPDATER_MODE
$waitPidRaw = $env:UTATAN_UPDATER_PID
$expectedVersion = $env:UTATAN_UPDATER_VERSION
$appDirRaw = $env:UTATAN_UPDATER_APP_DIR
$storageDirRaw = $env:UTATAN_UPDATER_STORAGE_DIR
$updateDirRaw = $env:UTATAN_UPDATER_UPDATE_DIR
$installerRaw = $env:UTATAN_UPDATER_INSTALLER
$newDirRaw = $env:UTATAN_UPDATER_NEW_DIR
$readyFileRaw = $env:UTATAN_UPDATER_READY
$runningFileRaw = $env:UTATAN_UPDATER_RUNNING

function Test-NoReparseAncestors {
    param([string]$PathToCheck)
    if ([string]::IsNullOrWhiteSpace($PathToCheck)) { return $false }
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

function Test-IsChildPath {
    param([string]$Child, [string]$Parent)
    $c = [System.IO.Path]::GetFullPath($Child).TrimEnd('\')
    $p = [System.IO.Path]::GetFullPath($Parent).TrimEnd('\') + '\'
    return $c.StartsWith($p, [System.StringComparison]::OrdinalIgnoreCase)
}

function Write-Utf8Atomic {
    param([string]$Path, [string]$Text)
    $tmp = $Path + ".tmp." + $PID
    [System.IO.File]::WriteAllText($tmp, $Text, (New-Object System.Text.UTF8Encoding($false)))
    Move-Item -LiteralPath $tmp -Destination $Path -Force
}

function Write-UpdateLog {
    param([string]$LogPath, [string]$Message)
    if ([string]::IsNullOrWhiteSpace($LogPath)) { return }
    try {
        $line = "[{0}] {1}`r`n" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
        [System.IO.File]::AppendAllText($LogPath, $line, (New-Object System.Text.UTF8Encoding($false)))
    } catch {
        # Best effort logging
    }
}

function Show-RelaunchAlert {
    param([string]$Text)
    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction SilentlyContinue
        [System.Windows.Forms.MessageBox]::Show($Text, "Utatan 更新提示", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Warning) | Out-Null
    } catch {
        # Headless fallback
    }
}

if (($mode -ne "installed") -and ($mode -ne "portable")) { exit 2 }
$waitPid = 0
if (-not [int]::TryParse($waitPidRaw, [ref]$waitPid) -or $waitPid -le 0) { exit 2 }
if ([string]::IsNullOrWhiteSpace($expectedVersion) -or ($expectedVersion -notmatch '^(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})$')) { exit 2 }
if ([string]::IsNullOrWhiteSpace($appDirRaw) -or [string]::IsNullOrWhiteSpace($storageDirRaw) -or [string]::IsNullOrWhiteSpace($updateDirRaw)) { exit 2 }
if ([string]::IsNullOrWhiteSpace($readyFileRaw) -or [string]::IsNullOrWhiteSpace($runningFileRaw)) { exit 2 }

$appDir = [System.IO.Path]::GetFullPath($appDirRaw).TrimEnd('\')
$storageDir = [System.IO.Path]::GetFullPath($storageDirRaw).TrimEnd('\')
$updateDir = [System.IO.Path]::GetFullPath($updateDirRaw).TrimEnd('\')
$readyFile = [System.IO.Path]::GetFullPath($readyFileRaw)
$runningFile = [System.IO.Path]::GetFullPath($runningFileRaw)
$targetExe = Join-Path $appDir "Utatan.exe"

if (-not (Test-NoReparseAncestors $appDir) -or -not (Test-NoReparseAncestors $storageDir) -or -not (Test-NoReparseAncestors $updateDir)) {
    exit 4
}
if (-not (Test-IsChildPath $readyFile $updateDir) -or -not (Test-IsChildPath $runningFile $updateDir)) {
    exit 3
}
if (-not (Test-Path -LiteralPath $targetExe) -or (Test-TreeHasReparsePoint $targetExe)) {
    exit 5
}

$installedMarkerPath = Join-Path $appDir "installed.json"
if ($mode -eq "installed") {
    $expectedInstallDir = [System.IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "Programs\Utatan")).TrimEnd('\')
    $expectedStorageDir = [System.IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "Utatan")).TrimEnd('\')
    if (-not $appDir.Equals($expectedInstallDir, [System.StringComparison]::OrdinalIgnoreCase)) {
        exit 5
    }
    if (-not $storageDir.Equals($expectedStorageDir, [System.StringComparison]::OrdinalIgnoreCase)) {
        exit 5
    }
    $expectedUpdateDir = [System.IO.Path]::GetFullPath((Join-Path $storageDir ".updates")).TrimEnd('\')
    if (-not $updateDir.Equals($expectedUpdateDir, [System.StringComparison]::OrdinalIgnoreCase)) {
        exit 3
    }
    if (-not (Test-Path -LiteralPath $installedMarkerPath) -or (Test-TreeHasReparsePoint $installedMarkerPath)) {
        exit 5
    }
    $markerText = (Get-Content -LiteralPath $installedMarkerPath -Raw -Encoding UTF8).Trim()
    if ($markerText -notmatch 'io\.github\.met-tk\.Utatan') {
        exit 5
    }
    if ([string]::IsNullOrWhiteSpace($installerRaw)) { exit 2 }
    $installer = [System.IO.Path]::GetFullPath($installerRaw)
    if (-not (Test-IsChildPath $installer $updateDir) -or -not (Test-Path -LiteralPath $installer) -or (Test-TreeHasReparsePoint $installer)) {
        exit 3
    }
    $expectedSetupName = "Utatan-$expectedVersion-setup-win-x64.exe"
    if (-not [System.IO.Path]::GetFileName($installer).Equals($expectedSetupName, [System.StringComparison]::OrdinalIgnoreCase)) {
        exit 3
    }
} else {
    if (Test-Path -LiteralPath $installedMarkerPath) {
        exit 5
    }
    if (-not $storageDir.Equals($appDir, [System.StringComparison]::OrdinalIgnoreCase)) {
        exit 5
    }
    $expectedUpdateDir = [System.IO.Path]::GetFullPath((Join-Path $storageDir ".updates")).TrimEnd('\')
    if (-not $updateDir.Equals($expectedUpdateDir, [System.StringComparison]::OrdinalIgnoreCase)) {
        exit 3
    }
    if ([string]::IsNullOrWhiteSpace($newDirRaw)) { exit 2 }
    $newDir = [System.IO.Path]::GetFullPath($newDirRaw).TrimEnd('\')
    if (-not (Test-IsChildPath $newDir $updateDir) -or -not (Test-Path -LiteralPath $newDir) -or (Test-TreeHasReparsePoint $newDir)) {
        exit 3
    }
}

$logsDir = Join-Path $storageDir "logs"
if (-not (Test-Path -LiteralPath $logsDir)) {
    New-Item -ItemType Directory -Path $logsDir -Force | Out-Null
}
if (-not (Test-NoReparseAncestors $logsDir)) {
    exit 4
}
$logFile = Join-Path $logsDir "update.log"
$failedFile = Join-Path $updateDir "failed"
$lockFile = Join-Path $updateDir "worker.lock"
$lockStream = $null

try {
    $lockStream = [System.IO.File]::Open($lockFile, [System.IO.FileMode]::OpenOrCreate, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
} catch {
    Write-UpdateLog $logFile "Another update worker is already holding worker.lock; exiting."
    exit 10
}

$updateSucceeded = $false
$handshakeCompleted = $false

try {
    Write-UpdateLog $logFile "Helper started (pid=$PID, mode=$mode, targetVersion=$expectedVersion, waitPid=$waitPid)"
    Write-Utf8Atomic $readyFile ([string]$PID)

    # Wait up to 20s for parent Utatan process to acknowledge and signal running
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (Test-Path -LiteralPath $runningFile) {
            $handshakeCompleted = $true
            break
        }
        if (-not (Get-Process -Id $waitPid -ErrorAction SilentlyContinue)) {
            Write-UpdateLog $logFile "Parent process exited before writing running handshake; aborting safely."
            exit 11
        }
        Start-Sleep -Milliseconds 100
    }
    if (-not $handshakeCompleted) {
        Write-UpdateLog $logFile "Timed out waiting for parent running handshake."
        exit 12
    }

    Remove-Item -LiteralPath $readyFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $runningFile -Force -ErrorAction SilentlyContinue
    Write-UpdateLog $logFile "Handshake complete; waiting for parent Utatan (pid=$waitPid) to exit."

    try {
        $parentProc = [System.Diagnostics.Process]::GetProcessById($waitPid)
        if ($parentProc -and -not $parentProc.HasExited) {
            $null = $parentProc.WaitForExit(60000)
        }
    } catch {
        # Parent already exited
    }

    # Double-check that no Utatan.exe process from $appDir still holds file locks
    $stillRunning = $true
    for ($i = 0; $i -lt 60; $i++) {
        $stillRunning = $false
        if (Get-Process -Id $waitPid -ErrorAction SilentlyContinue) {
            $stillRunning = $true
        } else {
            try {
                $procs = Get-CimInstance -ClassName Win32_Process -Filter "Name = 'Utatan.exe'" -ErrorAction SilentlyContinue
                foreach ($p in $procs) {
                    if ($p.ExecutablePath -and $p.ExecutablePath.Equals($targetExe, [System.StringComparison]::OrdinalIgnoreCase)) {
                        $stillRunning = $true
                        break
                    }
                }
            } catch {
                # Ignore CIM query failure if main PID already exited
            }
        }
        if (-not $stillRunning) { break }
        Start-Sleep -Milliseconds 250
    }

    if ($stillRunning -or (Get-Process -Id $waitPid -ErrorAction SilentlyContinue)) {
        throw "旧版本 Utatan 进程未能在等待窗口内退出，无法覆盖更新。"
    }
    Start-Sleep -Milliseconds 300

    if ($mode -eq "installed") {
        $innoLog = Join-Path $logsDir "inno-update.log"
        Write-UpdateLog $logFile "Launching silent Inno Setup installer: $installer"
        $innoArgs = @(
            '/SILENT',
            '/SUPPRESSMSGBOXES',
            '/NORESTART',
            '/SP-',
            '/CLOSEAPPLICATIONS',
            ('/LOG="' + $innoLog + '"')
        )
        $proc = Start-Process -FilePath $installer -ArgumentList $innoArgs -PassThru -Wait
        if ($null -eq $proc -or $proc.ExitCode -ne 0) {
            $code = if ($null -eq $proc) { -1 } else { $proc.ExitCode }
            throw "安装程序返回异常退出码（$code），请查看日志：$innoLog"
        }

        $verPath = Join-Path $appDir "VERSION"
        $installedVer = if (Test-Path -LiteralPath $verPath) { (Get-Content -LiteralPath $verPath -Raw -Encoding ASCII).Trim() } else { "" }
        if ($installedVer -ne $expectedVersion) {
            throw "安装完成后版本号校验不符（当前：$installedVer，预期：$expectedVersion）。"
        }
        Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue
        Write-UpdateLog $logFile "Installed update to $expectedVersion verified."
    } else {
        Write-UpdateLog $logFile "Applying portable update from $newDir to $appDir"
        if (Test-TreeHasReparsePoint $newDir) {
            throw "便携更新解包目录包含非法重解析点。"
        }
        $protected = @("data", ".updates", "installed.json")
        $items = Get-ChildItem -LiteralPath $newDir -Force | Where-Object {
            $protected -notcontains $_.Name.ToLowerInvariant()
        }
        foreach ($item in $items) {
            $dest = Join-Path $appDir $item.Name
            if (Test-TreeHasReparsePoint $dest) {
                throw "目标目录包含非法重解析点：$dest"
            }
        }

        $rollbackDir = Join-Path $updateDir ("rollback-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
        New-Item -ItemType Directory -Path $rollbackDir -Force | Out-Null
        $moved = New-Object System.Collections.ArrayList

        try {
            foreach ($item in $items) {
                $dest = Join-Path $appDir $item.Name
                $bak = $null
                if (Test-Path -LiteralPath $dest) {
                    $bak = Join-Path $rollbackDir $item.Name
                    Move-Item -LiteralPath $dest -Destination $bak -Force
                }
                $null = $moved.Add(@{ Dest = $dest; Backup = $bak })
                Move-Item -LiteralPath $item.FullName -Destination $dest -Force
            }

            $verPath = Join-Path $appDir "VERSION"
            $installedVer = if (Test-Path -LiteralPath $verPath) { (Get-Content -LiteralPath $verPath -Raw -Encoding ASCII).Trim() } else { "" }
            if ($installedVer -ne $expectedVersion) {
                throw "便携版替换后版本号校验不符（当前：$installedVer，预期：$expectedVersion）。"
            }
            Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue
        } catch {
            Write-UpdateLog $logFile ("Portable swap failed; rolling back: " + $_.Exception.Message)
            $rollbackOk = $true
            for ($idx = $moved.Count - 1; $idx -ge 0; $idx--) {
                $rec = $moved[$idx]
                try {
                    if (Test-Path -LiteralPath $rec.Dest) {
                        Remove-Item -LiteralPath $rec.Dest -Recurse -Force
                    }
                    if ($rec.Backup -and (Test-Path -LiteralPath $rec.Backup)) {
                        Move-Item -LiteralPath $rec.Backup -Destination $rec.Dest -Force
                    }
                } catch {
                    $rollbackOk = $false
                    Write-UpdateLog $logFile ("Rollback step failed for " + $rec.Dest + ": " + $_.Exception.Message)
                }
            }
            if ($rollbackOk) {
                Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue
            } else {
                Write-UpdateLog $logFile ("Preserved rollback directory due to incomplete restore: " + $rollbackDir)
            }
            throw
        }

        Remove-Item -LiteralPath $newDir -Recurse -Force -ErrorAction SilentlyContinue
        Get-ChildItem -LiteralPath $updateDir -Filter "Utatan-*.zip" -File -ErrorAction SilentlyContinue |
            Remove-Item -Force -ErrorAction SilentlyContinue
        Write-UpdateLog $logFile "Portable update to $expectedVersion verified."
    }

    if (Test-Path -LiteralPath $failedFile) {
        Remove-Item -LiteralPath $failedFile -Force -ErrorAction SilentlyContinue
    }
    $updateSucceeded = $true
} catch {
    $errMsg = $_.Exception.Message
    Write-UpdateLog $logFile ("Update failed: " + $errMsg)
    try {
        Write-Utf8Atomic $failedFile ($errMsg + "`n日志：" + $logFile)
    } catch {
        # Best effort failure persistence
    }
} finally {
    Remove-Item -LiteralPath $readyFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $runningFile -Force -ErrorAction SilentlyContinue
    if ($null -ne $lockStream) {
        try { $lockStream.Close() } catch {}
        Remove-Item -LiteralPath $lockFile -Force -ErrorAction SilentlyContinue
    }
}

if ($handshakeCompleted) {
    if (Test-Path -LiteralPath $targetExe) {
        try {
            Write-UpdateLog $logFile ("Relaunching Utatan.exe (success=$updateSucceeded)")
            Start-Process -FilePath $targetExe -WorkingDirectory $appDir | Out-Null
        } catch {
            Write-UpdateLog $logFile ("Relaunch failed: " + $_.Exception.Message)
            Show-RelaunchAlert ("Utatan 更新流程已结束，但未能自动重新启动程序。`n请手动打开 Utatan，或查看更新日志：`n" + $logFile)
        }
    } else {
        Show-RelaunchAlert ("未找到 Utatan.exe，请重新安装或查看日志：`n" + $logFile)
    }
}

if (-not $updateSucceeded) {
    exit 1
}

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
    $stack = New-Object System.Collections.Generic.Stack[string]
    $stack.Push([System.IO.Path]::GetFullPath($RootPath))
    while ($stack.Count -gt 0) {
        $current = $stack.Pop()
        $attrs = [System.IO.File]::GetAttributes($current)
        if (($attrs -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            return $true
        }
        if (($attrs -band [System.IO.FileAttributes]::Directory) -ne 0) {
            foreach ($child in [System.IO.Directory]::EnumerateFileSystemEntries($current)) {
                $stack.Push($child)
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
    if (($env:UTATAN_UPDATER_HEADLESS -eq "1") -or (-not [Environment]::UserInteractive)) {
        return
    }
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

if (-not (Test-NoReparseAncestors $appDir) -or -not (Test-NoReparseAncestors $storageDir) -or -not (Test-NoReparseAncestors $updateDir) -or -not (Test-NoReparseAncestors $readyFile) -or -not (Test-NoReparseAncestors $runningFile)) {
    exit 4
}
if (-not (Test-IsChildPath $readyFile $updateDir) -or -not (Test-IsChildPath $runningFile $updateDir)) {
    exit 3
}
if (-not (Test-Path -LiteralPath $targetExe -PathType Leaf) -or (Test-TreeHasReparsePoint $targetExe)) {
    exit 5
}

$installedMarkerPath = Join-Path $appDir "installed.json"
if ($mode -eq "installed") {
    $localAppData = [Environment]::GetFolderPath("LocalApplicationData")
    if ([string]::IsNullOrWhiteSpace($localAppData)) { $localAppData = $env:LOCALAPPDATA }
    if ([string]::IsNullOrWhiteSpace($localAppData)) { exit 5 }
    $expectedInstallDir = [System.IO.Path]::GetFullPath((Join-Path $localAppData "Programs\Utatan")).TrimEnd('\')
    $expectedStorageDir = [System.IO.Path]::GetFullPath((Join-Path $localAppData "Utatan")).TrimEnd('\')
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
    if (-not (Test-Path -LiteralPath $installedMarkerPath -PathType Leaf) -or (Test-TreeHasReparsePoint $installedMarkerPath)) {
        exit 5
    }
    $markerText = (Get-Content -LiteralPath $installedMarkerPath -Raw -Encoding UTF8).Trim()
    if ($markerText -notmatch 'io\.github\.met-tk\.Utatan') {
        exit 5
    }
    if ([string]::IsNullOrWhiteSpace($installerRaw)) { exit 2 }
    $installer = [System.IO.Path]::GetFullPath($installerRaw)
    if (-not (Test-IsChildPath $installer $updateDir) -or -not (Test-Path -LiteralPath $installer -PathType Leaf) -or (Test-TreeHasReparsePoint $installer)) {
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
    $newExe = Join-Path $newDir "Utatan.exe"
    # Fast pre-handshake check (O(1)) so launcher's 10s ready timeout cannot trip on large trees;
    # full recursive reparse scan of $newDir runs immediately after handshake commit.
    if (-not (Test-IsChildPath $newDir $updateDir) -or -not (Test-NoReparseAncestors $newDir) -or -not (Test-Path -LiteralPath $newExe -PathType Leaf) -or (Test-TreeHasReparsePoint $newExe)) {
        exit 3
    }
}

# Pin the parent process handle BEFORE publishing readiness so OS PID reuse cannot race the wait.
$parentProc = $null
try {
    $parentProc = Get-Process -Id $waitPid -ErrorAction Stop
    $null = $parentProc.Handle
} catch {
    exit 11
}

$logsDir = Join-Path $storageDir "logs"
if (-not (Test-Path -LiteralPath $logsDir)) {
    [void][System.IO.Directory]::CreateDirectory($logsDir)
}
if (-not (Test-NoReparseAncestors $logsDir)) {
    if ($null -ne $parentProc) { $parentProc.Dispose() }
    exit 4
}
$logFile = Join-Path $logsDir "update.log"
$failedFile = Join-Path $updateDir "failed"
$lockFile = Join-Path $updateDir "worker.lock"
$lockStream = $null

try {
    # Hold non-read/write-shared lock (Delete allowed) matching OnKyou's worker.lock semantics.
    $lockStream = [System.IO.File]::Open($lockFile, [System.IO.FileMode]::OpenOrCreate, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::Delete)
} catch {
    Write-UpdateLog $logFile "Another update worker is already holding worker.lock; exiting."
    if ($null -ne $parentProc) { $parentProc.Dispose() }
    exit 10
}

$updateSucceeded = $false
$handshakeCompleted = $false

try {
    Write-UpdateLog $logFile "Helper started (pid=$PID, mode=$mode, targetVersion=$expectedVersion, waitPid=$waitPid)"
    Write-Utf8Atomic $readyFile ([string]$PID)

    function Test-RunningCommitted {
        if (-not [System.IO.File]::Exists($runningFile)) { return $false }
        $runningPid = [System.IO.File]::ReadAllText($runningFile).Trim()
        return ($runningPid -eq [string]$PID)
    }

    # Wait up to 30s for parent Utatan to atomically rename ready-<uuid> -> running (preserving our PID).
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    while ([DateTime]::UtcNow -lt $deadline) {
        if ([System.IO.File]::Exists($runningFile)) {
            try {
                if (Test-RunningCommitted) {
                    $handshakeCompleted = $true
                    break
                }
            } catch {
                # Transient AV or mid-rename lock: retry without falling through to HasExited check.
                Start-Sleep -Milliseconds 50
                continue
            }
        }
        if (-not [System.IO.File]::Exists($readyFile) -and -not [System.IO.File]::Exists($runningFile)) {
            Start-Sleep -Milliseconds 30
            if ([System.IO.File]::Exists($runningFile)) { continue }
            Write-UpdateLog $logFile "Parent cancelled before committing running handshake; aborting safely."
            exit 13
        }
        if ($parentProc.HasExited) {
            # Re-check runningFile after parent exit (bounded retry) to eliminate rename-then-exit TOCTOU.
            for ($retry = 0; $retry -lt 5; $retry++) {
                try {
                    if (Test-RunningCommitted) {
                        $handshakeCompleted = $true
                        break
                    }
                } catch {
                    # Transient lock
                }
                Start-Sleep -Milliseconds 40
            }
            if ($handshakeCompleted) { break }
            Write-UpdateLog $logFile "Parent process exited before committing running handshake; aborting safely."
            exit 11
        }
        Start-Sleep -Milliseconds 50
    }
    if (-not $handshakeCompleted) {
        Write-UpdateLog $logFile "Timed out waiting for parent running handshake."
        exit 12
    }

    Write-UpdateLog $logFile "Handshake committed; waiting for parent Utatan (pid=$waitPid) to exit."
    if (-not $parentProc.WaitForExit(60000)) {
        throw "旧版本 Utatan 进程未能在等待窗口内退出，无法覆盖更新。"
    }

    # Double-check no other Utatan.exe process from $appDir still holds file locks.
    $stillRunning = $true
    for ($i = 0; $i -lt 120; $i++) {
        $locked = Get-Process -Name "Utatan" -ErrorAction SilentlyContinue | Where-Object {
            try { $_.Path -and $_.Path.Equals($targetExe, [System.StringComparison]::OrdinalIgnoreCase) } catch { $false }
        }
        if (-not $locked) {
            $stillRunning = $false
            break
        }
        Start-Sleep -Milliseconds 150
    }
    if ($stillRunning) {
        throw "旧版本 Utatan 进程仍占用程序文件，无法覆盖更新。"
    }
    Start-Sleep -Milliseconds 250

    if ($mode -eq "installed") {
        $innoLog = Join-Path $logsDir "inno-update.log"
        Write-UpdateLog $logFile "Launching silent Inno Setup installer: $installer"
        $innoArgs = '/SILENT /SUPPRESSMSGBOXES /NORESTART /SP- /CLOSEAPPLICATIONS /LOG="' + $innoLog + '"'
        $setup = Start-Process -FilePath $installer -WorkingDirectory $updateDir -ArgumentList $innoArgs -PassThru
        if ($null -eq $setup) {
            throw "无法启动安装程序：$installer"
        }
        $null = $setup.Handle
        $setup.WaitForExit()
        $exitCode = $setup.ExitCode
        $setup.Dispose()
        Write-UpdateLog $logFile ("Installer finished with exit code " + $exitCode)
        if ($exitCode -ne 0) {
            throw "安装程序返回异常退出码（$exitCode），请查看日志：$innoLog"
        }

        $verPath = Join-Path $appDir "VERSION"
        $installedVer = if (Test-Path -LiteralPath $verPath -PathType Leaf) { (Get-Content -LiteralPath $verPath -Raw -Encoding ASCII).Trim() } else { "" }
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
        $items = @(Get-ChildItem -LiteralPath $newDir -Force | Where-Object {
            $protected -notcontains $_.Name.ToLowerInvariant()
        })
        foreach ($item in $items) {
            $dest = Join-Path $appDir $item.Name
            if (Test-TreeHasReparsePoint $dest) {
                throw "目标目录包含非法重解析点：$dest"
            }
        }

        $rollbackDir = Join-Path $updateDir "rollback"
        if (Test-Path -LiteralPath $rollbackDir) {
            $rollbackDir = Join-Path $updateDir ("rollback-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
        }
        [void][System.IO.Directory]::CreateDirectory($rollbackDir)
        $backedUp = New-Object System.Collections.ArrayList
        $applied = New-Object System.Collections.ArrayList

        try {
            # Pass 1 (OnKyou pattern): move existing files to rollback FIRST before moving any new files in.
            foreach ($item in $items) {
                $dest = Join-Path $appDir $item.Name
                if (Test-Path -LiteralPath $dest) {
                    $bak = Join-Path $rollbackDir $item.Name
                    Move-Item -LiteralPath $dest -Destination $bak -Force
                    $null = $backedUp.Add(@{ Dest = $dest; Backup = $bak })
                }
            }

            # Pass 2: move staged new files into appDir.
            foreach ($item in $items) {
                $dest = Join-Path $appDir $item.Name
                Move-Item -LiteralPath $item.FullName -Destination $dest -Force
                $null = $applied.Add($dest)
            }

            $verPath = Join-Path $appDir "VERSION"
            $installedVer = if (Test-Path -LiteralPath $verPath -PathType Leaf) { (Get-Content -LiteralPath $verPath -Raw -Encoding ASCII).Trim() } else { "" }
            if ($installedVer -ne $expectedVersion) {
                throw "便携版替换后版本号校验不符（当前：$installedVer，预期：$expectedVersion）。"
            }
            Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue
        } catch {
            Write-UpdateLog $logFile ("Portable swap failed; rolling back: " + $_.Exception.Message)
            $rollbackOk = $true
            for ($idx = $applied.Count - 1; $idx -ge 0; $idx--) {
                $dest = $applied[$idx]
                try {
                    if (Test-Path -LiteralPath $dest) {
                        Remove-Item -LiteralPath $dest -Recurse -Force
                    }
                } catch {
                    $rollbackOk = $false
                    Write-UpdateLog $logFile ("Rollback cleanup failed for " + $dest + ": " + $_.Exception.Message)
                }
            }
            for ($idx = $backedUp.Count - 1; $idx -ge 0; $idx--) {
                $rec = $backedUp[$idx]
                try {
                    if (Test-Path -LiteralPath $rec.Backup) {
                        Move-Item -LiteralPath $rec.Backup -Destination $rec.Dest -Force
                    }
                } catch {
                    $rollbackOk = $false
                    Write-UpdateLog $logFile ("Rollback restore failed for " + $rec.Dest + ": " + $_.Exception.Message)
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
        try { $lockStream.Dispose() } catch {}
        Remove-Item -LiteralPath $lockFile -Force -ErrorAction SilentlyContinue
    }
    if ($null -ne $parentProc) {
        try { $parentProc.Dispose() } catch {}
    }
}

if ($handshakeCompleted) {
    if (Test-Path -LiteralPath $targetExe -PathType Leaf) {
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

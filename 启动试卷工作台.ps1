param(
    [switch]$NoBrowser,
    [ValidateRange(1024, 65535)][int]$Port = 8765
)
$ErrorActionPreference = 'Stop'
$dataDir = if ($env:WORKBENCH_DATA_DIR) {
    if ([System.IO.Path]::IsPathRooted($env:WORKBENCH_DATA_DIR)) { $env:WORKBENCH_DATA_DIR } else { Join-Path $PSScriptRoot $env:WORKBENCH_DATA_DIR }
} else {
    Join-Path $PSScriptRoot 'workbench_data'
}
$taskLogRel = 'workbench_data\runtime\logs\workbench-startup.log'
$taskLog = Join-Path $dataDir 'runtime\logs\workbench-startup.log'
try {
    Set-Location -LiteralPath $PSScriptRoot
    [System.IO.Directory]::CreateDirectory((Split-Path -Parent $taskLog)) | Out-Null
    $env:PYTHONIOENCODING = 'utf-8'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $taskPython = $env:EXAM_WORKBENCH_PYTHON
    if ($taskPython -and -not [System.IO.Path]::IsPathRooted($taskPython)) {
        $taskPython = Join-Path $PSScriptRoot $taskPython
    }
    if (-not $taskPython -or -not (Test-Path -LiteralPath $taskPython)) {
        $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
        if (Test-Path -LiteralPath $venvPython) {
            $taskPython = $venvPython
        } else {
            $cmd = Get-Command python -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike '*\Microsoft\WindowsApps\*' } | Select-Object -First 1
            if ($cmd) { $taskPython = $cmd.Source }
        }
    }
    if (-not $taskPython -or -not (Test-Path -LiteralPath $taskPython)) {
        throw "找不到可用的 Python 环境（请检查项目目录下的 .venv 或设置 EXAM_WORKBENCH_PYTHON）。"
    }
    Write-Host "试卷工作台：http://127.0.0.1:$Port"
    Write-Host "启动日志：$taskLogRel"
    Write-Host '启动完成后自动打开浏览器；使用时请保持此窗口开启。'
    Write-Host '快捷键：按 Ctrl+R 重启工作台服务；按 Ctrl+C 停止服务。' -ForegroundColor Cyan

    function Stop-WorkbenchProcess {
        param([System.Diagnostics.Process]$Process)
        if (-not $Process -or $Process.HasExited) { return }
        try {
            & taskkill.exe /PID $Process.Id /T /F *> $null
        } catch {}
        if (-not $Process.HasExited) {
            try { $Process.Kill() } catch {}
        }
        try { $Process.WaitForExit(3000) | Out-Null } catch {}
    }

    $isRestart = $false

    while ($true) {
        $taskArguments = @('-B', '-u', 'run_workbench.py', '--port', "$Port", '--log-file', "`"$taskLog`"")
        if (-not $NoBrowser -and -not $isRestart) { $taskArguments += '--open-browser' }

        $ErrorActionPreference = 'Continue'
        $proc = Start-Process -FilePath $taskPython -ArgumentList $taskArguments -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru
        $restartRequested = $false

        try {
            while (-not $proc.HasExited) {
                if (-not [Console]::IsInputRedirected -and [Console]::KeyAvailable) {
                    $key = [Console]::ReadKey($true)
                    if ($key.Key -eq [ConsoleKey]::R -and $key.Modifiers -eq [ConsoleModifiers]::Control) {
                        $restartRequested = $true
                        break
                    }
                }
                Start-Sleep -Milliseconds 100
            }
        } finally {
            if ($restartRequested -or -not $proc.HasExited) {
                Stop-WorkbenchProcess -Process $proc
            }
        }

        if ($restartRequested) {
            Write-Host ''
            Write-Host '[Ctrl+R] 正在重启工作台服务...' -ForegroundColor Yellow
            $isRestart = $true
            Start-Sleep -Milliseconds 200
            continue
        }

        $taskExit = $proc.ExitCode
        $ErrorActionPreference = 'Stop'
        exit $taskExit
    }
} catch {
    $taskMessage = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 启动失败：$($_.Exception.Message)"
    Write-Host $taskMessage -ForegroundColor Red
    try { [System.IO.File]::AppendAllText($taskLog, $taskMessage + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false)) } catch {}
    exit 1
}

# 本机一键初始化环境、构建前端并启动火眼（http://127.0.0.1:8765）
[CmdletBinding()]
param(
    [ValidateRange(1024,65535)]
    [int]$Port = 8765,
    [switch]$Background
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($Background -and (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)) {
    throw "Port $Port is already in use. Choose a free port with -Port."
}
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python virtual environment.' }
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
}
Write-Host "Huoyan is starting: http://127.0.0.1:$Port"
if ($env:HUOYAN_LOCAL_PREVIEW_DIR) {
    & $python -m scripts.prepare_agentarts_preview $env:HUOYAN_LOCAL_PREVIEW_DIR
} else {
    & $python scripts/build_assets.py
}
if ($LASTEXITCODE -ne 0) { throw 'Could not build browser assets.' }
if ($Background) {
    $logDirectory = if ($env:HUOYAN_LOCAL_PREVIEW_DIR) { $env:HUOYAN_LOCAL_PREVIEW_DIR } else { Join-Path $PSScriptRoot 'data\runtime' }
    [void][System.IO.Directory]::CreateDirectory($logDirectory)
    $logPrefix = 'background-{0}-{1}' -f $Port, (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
    $outputLog = Join-Path $logDirectory "$logPrefix.out.log"
    $errorLog = Join-Path $logDirectory "$logPrefix.err.log"
    $server = Start-Process -FilePath $python -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port") `
        -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $outputLog -RedirectStandardError $errorLog
    $deadline = [DateTime]::UtcNow.AddSeconds(25)
    while (-not $server.HasExited -and [DateTime]::UtcNow -lt $deadline) {
        try {
            $status = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/status" -TimeoutSec 2
        } catch {
            Start-Sleep -Milliseconds 300
            continue
        }
        $listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        if ($listener -and $status.mode -eq 'local' -and ($env:HUOYAN_AGENTARTS_GATEWAY_VERIFIED -ne '1' -or $status.agentarts_gateway_verified)) {
            $listenerProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
            if ($listenerProcess.ProcessId -eq $server.Id -or $listenerProcess.ParentProcessId -eq $server.Id) {
                Write-Host "Huoyan is running in the background: http://127.0.0.1:$Port/status"
                Write-Host "Server PID: $($listener.OwningProcess). You can close this terminal."
                return
            }
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Could not confirm Huoyan startup on port $Port. See $errorLog"
}
Write-Host 'Keep this terminal open. Press Ctrl+C to stop.'
& $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port

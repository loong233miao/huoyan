# 启动带 180 天 Cookie 访客隔离的临时分享服务与安全隧道
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$runtime = Join-Path $PSScriptRoot 'data\runtime\sharing'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$tunnelExe = Join-Path $runtime 'cloudflared.exe'
$state = Join-Path $runtime 'processes.json'
if (Test-Path -LiteralPath $state) {
    $old = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
    if ((Get-Process -Id $old.server -ErrorAction SilentlyContinue) -or (Get-Process -Id $old.tunnel -ErrorAction SilentlyContinue)) {
        throw 'Sharing may already be running. Run stop-share.ps1 first.'
    }
}
if (Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue) { throw 'Port 8766 is already in use.' }
if (-not (Test-Path -LiteralPath $tunnelExe)) { throw 'Verified cloudflared executable is missing.' }
$expected = 'D5C1D82031DA6253DCDCFF64C944CD0FE063016EDEB2E4FD088075FC9BD52D0A'
if ((Get-FileHash -LiteralPath $tunnelExe -Algorithm SHA256).Hash -ne $expected) { throw 'cloudflared SHA-256 mismatch.' }
& $python scripts/share_state.py prepare
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare sharing state.' }
$server = $null
$tunnel = $null
& $python scripts/build_assets.py
if ($LASTEXITCODE -ne 0) { throw 'Could not build browser assets.' }
try {
    # The cap includes idle browser/tunnel connections, not just running analyses.
    $server = Start-Process -FilePath $python -ArgumentList '-m uvicorn app.sharing:shared_app --factory --host 127.0.0.1 --port 8766 --no-proxy-headers --limit-concurrency 128 --backlog 128' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime 'server.out.log') -RedirectStandardError (Join-Path $runtime 'server.err.log')
    Start-Sleep -Seconds 2
    if ($server.HasExited) { throw 'Sharing server did not start. See server.err.log.' }
    $tunnel = Start-Process -FilePath $tunnelExe -ArgumentList 'tunnel --url http://127.0.0.1:8766 --protocol http2 --no-autoupdate' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime 'tunnel.out.log') -RedirectStandardError (Join-Path $runtime 'tunnel.err.log')
    @{server=$server.Id; tunnel=$tunnel.Id; serverStarted=$server.StartTime.ToUniversalTime().ToString('o'); tunnelStarted=$tunnel.StartTime.ToUniversalTime().ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath $state -Encoding utf8
    $url = $null
    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 2
        if ($tunnel.HasExited) { throw 'Tunnel exited; see tunnel.err.log.' }
        $log = Get-Content -LiteralPath (Join-Path $runtime 'tunnel.err.log') -Raw -ErrorAction SilentlyContinue
        $match = [regex]::Match([string]$log, 'https://[a-z0-9-]+\.trycloudflare\.com')
        if ($match.Success) { $url = $match.Value; break }
    }
    if (-not $url) { throw 'No tunnel URL received within 90 seconds.' }
    & $python scripts/share_state.py publish $url
    if ($LASTEXITCODE -ne 0) { throw 'Could not register public hostname.' }
    Write-Host 'Sharing started. Credentials: data/runtime/sharing/share-info.txt'
    Write-Host 'Stop sharing: .\stop-share.ps1'
} catch {
    if ($tunnel -and -not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id }
    if ($server -and -not $server.HasExited) { Stop-Process -Id $server.Id }
    throw
}

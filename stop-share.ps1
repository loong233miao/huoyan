# 停止临时分享服务与隧道进程并清理运行态记录
$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot 'data\runtime\sharing'
$state = Join-Path $runtime 'processes.json'
if (-not (Test-Path -LiteralPath $state)) { Write-Host 'No sharing process recorded.'; return }
$saved = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
foreach ($role in @('tunnel', 'server')) {
    $process = Get-Process -Id $saved.$role -ErrorAction SilentlyContinue
    $started = $saved.("${role}Started")
    if ($process -and $process.StartTime.ToUniversalTime().ToString('o') -eq $started) {
        Stop-Process -Id $process.Id
        Write-Host "Stopped sharing $role."
    }
}
$config = Join-Path $runtime 'config.json'
if (Test-Path -LiteralPath $config) {
    $cfg = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json
    $cfg.hostname = ''
    $cfg | ConvertTo-Json | Set-Content -LiteralPath $config -Encoding utf8
}
Write-Host 'Sharing stopped. Guest workspaces are retained on disk.'

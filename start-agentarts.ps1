[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$Questions = $true,
    [switch]$Background = $true,
    [switch]$WaitForPort,
    [ValidateRange(1024,65535)]
    [int]$Port = 8764,
    [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')]
    [string]$Endpoint = 'Latest'
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Run .\start.ps1 once to install the local Python environment.'
}
'from apig_sdk import signer; signer.Signer(algorithm="V11-HMAC-SHA256", region_id="cn-southwest-2")' | & $python -
if ($LASTEXITCODE -ne 0) {
    throw 'Install the Huawei Cloud API Gateway Python signing SDK documented in docs.'
}
$listener = $null
if (-not $CheckOnly) {
    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($listener -and -not $WaitForPort) {
        throw "Port $Port is already in use. To switch from a foreground Huoyan server, run .\start-agentarts.ps1 -Port $Port -WaitForPort."
    }
    if ($listener) {
        Write-Host "Keep the old Huoyan window open until the new credentials have been verified."
    }
}

function Read-PrivateValue([string]$Prompt) {
    $secret = Read-Host -Prompt $Prompt -AsSecureString
    try {
        if ($secret.Length -eq 0) { return '' }
        return ([pscredential]::new('local', $secret)).GetNetworkCredential().Password.Trim()
    } finally {
        $secret.Dispose()
    }
}

$config = @{
    HUOYAN_AGENTARTS_AUTH = 'iam'
    HUOYAN_AGENTARTS_REGION = 'cn-southwest-2'
    HUOYAN_AGENTARTS_URL = "https://defaultgw-g42tomjygy.cn-southwest-2.huaweicloud-agentarts.com/runtimes/huoyan-runtime/invocations?endpoint=$Endpoint"
    HUOYAN_AGENTARTS_QUESTIONS = if ($Questions) { '1' } else { '0' }
    HUOYAN_AGENTARTS_GATEWAY_VERIFIED = '0'
    HUOYAN_LOCAL_PREVIEW_DIR = Join-Path $PSScriptRoot "data\runtime\agentarts-preview-$Port"
    HUAWEICLOUD_SDK_AK = $null
    HUAWEICLOUD_SDK_SK = $null
    HUAWEICLOUD_SDK_SECURITY_TOKEN = $null
}
$previous = @{}
Push-Location -LiteralPath $PSScriptRoot
try {
    foreach ($name in $config.Keys) {
        $path = 'Env:' + $name
        if (Test-Path -LiteralPath $path) { $previous[$name] = (Get-Item -LiteralPath $path).Value }
        if ($null -eq $config[$name]) {
            Remove-Item -LiteralPath $path -ErrorAction SilentlyContinue
        } else {
            Set-Item -LiteralPath $path -Value $config[$name]
        }
    }
    $env:HUAWEICLOUD_SDK_AK = Read-PrivateValue 'Huawei IAM Access Key (AK)'
    $env:HUAWEICLOUD_SDK_SK = Read-PrivateValue 'Huawei IAM Secret Key (SK)'
    if (-not $env:HUAWEICLOUD_SDK_AK -or -not $env:HUAWEICLOUD_SDK_SK) { throw 'Both AK and SK are required.' }
    $token = Read-PrivateValue 'Huawei IAM security token (press Enter for a non-temporary key)'
    if ($token) { $env:HUAWEICLOUD_SDK_SECURITY_TOKEN = $token }

    $probe = @'
import os
import httpx
from app.agentarts import AgentArts

runtime = AgentArts.from_env()
stage = 'plan'
try:
    runtime.bound('annual', lambda: {'status': 'not_found', 'facts': []})
    print('AgentArts IAM verified: verify_filing (no model call).')
    if os.getenv('HUOYAN_AGENTARTS_QUESTIONS') == '1':
        stage = 'question_check'
        runtime.check_question_workflow()
        print('AgentArts question workflow verified (no model call).')
except httpx.HTTPStatusError as error:
    raise SystemExit(f'AgentArts {stage} returned HTTP {error.response.status_code}.') from None
except (httpx.RequestError, ValueError) as error:
    raise SystemExit(f'AgentArts {stage} failed: {type(error).__name__}.') from None
'@
    $probe | & $python -
    if ($LASTEXITCODE -ne 0) { throw 'AgentArts gateway verification did not pass.' }
    $env:HUOYAN_AGENTARTS_GATEWAY_VERIFIED = '1'
    if ($listener) {
        $ownerId = $listener.OwningProcess
        Write-Host "Verified. In the OLD Huoyan window for port $Port (server PID $ownerId), press Ctrl+C within 10 minutes. Keep THIS window open."
        Wait-Process -Id $ownerId -Timeout 600 -ErrorAction SilentlyContinue
        if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
            throw "Port $Port is still occupied. No new server was started."
        }
    }
    if (-not $CheckOnly) { & (Join-Path $PSScriptRoot 'start.ps1') -Port $Port -Background:$Background }
} finally {
    foreach ($name in $config.Keys) {
        $path = 'Env:' + $name
        if ($previous.ContainsKey($name)) {
            Set-Item -LiteralPath $path -Value $previous[$name]
        } else {
            Remove-Item -LiteralPath $path -ErrorAction SilentlyContinue
        }
    }
    Pop-Location
}

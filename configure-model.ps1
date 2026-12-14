$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Start the local project once to install its Python environment.' }
& $python -m scripts.model_setup setup
if ($LASTEXITCODE -ne 0) { throw 'Model settings were not saved.' }

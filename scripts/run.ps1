$ErrorActionPreference = 'Stop'

$repositoryRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repositoryRoot

& (Join-Path $PSScriptRoot 'setup-model.ps1')
if ($LASTEXITCODE -ne 0) {
    throw 'MolGpKa setup failed; the application was not started.'
}

$python = Join-Path $repositoryRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw 'Python environment is missing. Run .\scripts\setup.ps1 first.'
}

$port = if ($env:PURIFICATION_PORT) { $env:PURIFICATION_PORT } else { '8765' }
& $python -m uvicorn purification.main:app --host 127.0.0.1 --port $port
if ($LASTEXITCODE -ne 0) {
    throw 'Application startup failed.'
}

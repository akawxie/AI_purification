$ErrorActionPreference = 'Stop'

$repositoryRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repositoryRoot

& (Join-Path $PSScriptRoot 'setup-model.ps1')
if ($LASTEXITCODE -ne 0) {
    throw 'MolGpKa setup failed.'
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'Install uv first (https://docs.astral.sh/uv/getting-started/installation/), then rerun .\scripts\setup.ps1.'
}

uv venv --python 3.11 --allow-existing .venv
if ($LASTEXITCODE -ne 0) {
    throw 'Could not create the Python 3.11 virtual environment.'
}

$python = Join-Path $repositoryRoot '.venv\Scripts\python.exe'
uv pip install --python $python -r requirements.lock
if ($LASTEXITCODE -ne 0) {
    throw 'Could not install the locked Python dependencies.'
}

uv pip install --python $python --no-deps -e .
if ($LASTEXITCODE -ne 0) {
    throw 'Could not install the project in editable mode.'
}

Write-Host 'Installed. Start with: .\scripts\run.ps1'

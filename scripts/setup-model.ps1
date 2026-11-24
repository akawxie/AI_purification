$ErrorActionPreference = 'Stop'

$repositoryRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repositoryRoot

$modelCommit = '4dc835219baad18c2e705274ac54d49597703966'
$modelPath = Join-Path $repositoryRoot 'vendor\MolGpKa'
$modelUrl = 'https://github.com/Xundrug/MolGpKa.git'
$expectedHashes = @{
    'weight_acid.pth' = 'e0cb05874937f17a4df6943f37beff1c76d14d760787c57d553ac56390147b39'
    'weight_base.pth' = '212021f43168208bd67a5c15750f9a176cf4d5906d73a85718f4b15ff8d4b95d'
}

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw 'Git is required to download the pinned MolGpKa model.'
}

New-Item -ItemType Directory -Force (Join-Path $repositoryRoot 'vendor') | Out-Null
if (-not (Test-Path $modelPath)) {
    & git clone --quiet $modelUrl $modelPath
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not clone MolGpKa. Check your internet connection and GitHub access.'
    }
}
elseif (-not (Test-Path (Join-Path $modelPath '.git'))) {
    throw "The model directory exists but is not a Git checkout: $modelPath"
}

$currentCommit = (& git -C $modelPath rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0) {
    throw "Could not read the MolGpKa checkout at $modelPath"
}

if ($currentCommit -ne $modelCommit) {
    $changes = & git -C $modelPath status --porcelain
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect the MolGpKa checkout at $modelPath"
    }
    if ($changes) {
        throw "MolGpKa has local changes. Preserve or resolve them before switching to pinned commit $modelCommit."
    }

    & git -C $modelPath fetch --quiet origin $modelCommit
    if ($LASTEXITCODE -ne 0) {
        throw "Could not fetch pinned MolGpKa commit $modelCommit."
    }
    & git -C $modelPath checkout --quiet --detach $modelCommit
    if ($LASTEXITCODE -ne 0) {
        throw "Could not check out pinned MolGpKa commit $modelCommit."
    }
}

foreach ($file in $expectedHashes.Keys) {
    $filePath = Join-Path $modelPath "models\$file"
    if (-not (Test-Path $filePath)) {
        throw "Required MolGpKa model file is missing: $filePath"
    }
    $actualHash = (Get-FileHash -Algorithm SHA256 $filePath).Hash.ToLowerInvariant()
    if ($actualHash -ne $expectedHashes[$file]) {
        throw "MolGpKa model checksum mismatch for $file. Expected $($expectedHashes[$file]), got $actualHash."
    }
}

$patterns = Join-Path $modelPath 'src\utils\smarts_pattern.tsv'
if (-not (Test-Path $patterns)) {
    throw "Required MolGpKa site-pattern file is missing: $patterns"
}

Write-Host "MolGpKa is ready at pinned commit $modelCommit."

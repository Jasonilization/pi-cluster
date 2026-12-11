# ATLAS easy installer for Windows.
# Usage:  powershell -ExecutionPolicy Bypass -File .\install.ps1 [wizard flags, e.g. --yes --port 8840]
# Or simply double-click install.bat.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$wizardArgs = @($args)
$skipBuild = $wizardArgs -contains "--skip-build"

Write-Host "==> ATLAS installer (Windows)"

$python = $null
foreach ($candidate in @("py", "python")) {
    $found = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($found) { $python = $candidate; break }
}
if (-not $python) {
    Write-Host "error: Python 3.9+ not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then re-run." -ForegroundColor Red
    exit 1
}
if ($python -eq "py") {
    & py -3 --version
} else {
    & python --version
}

function Invoke-Python {
    param([string[]]$PythonArgs)
    if ($python -eq "py") {
        & py -3 @PythonArgs
    } else {
        & python @PythonArgs
    }
    if ($LASTEXITCODE -ne 0) { throw "Python failed with exit code $LASTEXITCODE" }
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "==> Creating virtual environment in .venv\"
    Invoke-Python @("-m", "venv", ".venv")
}
Write-Host "==> Installing Python packages"
& .venv\Scripts\python.exe -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }
& .venv\Scripts\python.exe -m pip install -r requirements-atlas.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

if (-not $skipBuild) {
    $node = Get-Command node -ErrorAction SilentlyContinue
    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if (-not $node -or -not $npm) {
        Write-Host "error: Node.js/npm not found (needed to build the web UI)." -ForegroundColor Red
        Write-Host "Install it with:  winget install OpenJS.NodeJS.LTS   (or https://nodejs.org/)"
        Write-Host "Then open a NEW terminal and re-run this installer."
        exit 1
    }
    $major = [int]((node --version) -replace '^v', '' -split '\.')[0]
    if ($major -lt 18) {
        Write-Host "error: Node $(node --version) is too old (need >= 18). Upgrade Node.js and re-run." -ForegroundColor Red
        exit 1
    }
    Write-Host "==> Building web UI (Node $(node --version))"
    Push-Location web
    if (Test-Path package-lock.json) { npm ci } else { npm install }
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm install failed" }
    npm run build
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm run build failed" }
    Pop-Location
}

Write-Host "==> Configuration wizard"
& .venv\Scripts\python.exe tools\atlas_setup.py @wizardArgs
exit $LASTEXITCODE

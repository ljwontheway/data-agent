# Start the Data Agent backend for local development.
# Usage: .\start_dev.ps1

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$repoRoot = Split-Path -Parent $PSScriptRoot
$rootEnv = Join-Path $repoRoot ".env"
$example = Join-Path $repoRoot ".env.example"
if (-not (Test-Path -LiteralPath $rootEnv) -and (Test-Path -LiteralPath $example)) {
    Copy-Item -LiteralPath $example -Destination $rootEnv
    Write-Host "Created $rootEnv from .env.example. Edit it before relying on local services."
}

$python = ""
$candidates = New-Object System.Collections.Generic.List[string]
$candidates.Add((Join-Path $PSScriptRoot ".venv\Scripts\python.exe"))
$candidates.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"))
$candidates.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"))
$candidates.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe"))
$candidates.Add("C:\Program Files\Python311\python.exe")
$candidates.Add("C:\Program Files\Python312\python.exe")
$candidates.Add("C:\Program Files\Python313\python.exe")

foreach ($name in @("python", "python3")) {
    $commands = @(Get-Command $name -All -ErrorAction SilentlyContinue)
    foreach ($cmd in $commands) {
        if ($cmd -and $cmd.Source) {
            $candidates.Add([string]$cmd.Source)
        }
    }
}
$candidates.Add((Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.14-64\python.exe"))
$candidates.Add((Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.13-64\python.exe"))
$candidates.Add((Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.12-64\python.exe"))
$candidates.Add((Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.11-64\python.exe"))

foreach ($candidate in $candidates) {
    if ([string]::IsNullOrWhiteSpace($candidate)) { continue }
    if ($candidate -like "*\WindowsApps\*") { continue }
    if (-not (Test-Path -LiteralPath $candidate)) { continue }
    $file = Get-Item -LiteralPath $candidate -Force
    if ($file.Length -le 0) { continue }
    $python = [string]$file.FullName
    break
}

if ([string]::IsNullOrWhiteSpace($python)) {
    Write-Host "No usable Python found."
    Write-Host "The python command on PATH is the Windows Store alias, not a real interpreter."
    Write-Host "Install Python 3.11+ and enable Add python.exe to PATH, or create .venv in this directory."
    exit 1
}

Write-Host "Using Python: $python"

& $python -c "import uvicorn"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing dependencies..."
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

Write-Host "Starting dev server: http://localhost:8000/docs"
& $python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

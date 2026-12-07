# One-shot gate (Windows): run every step, collect failures, exit non-zero at the end.
# Behavior mirrors scripts/check.sh. Compatible with Windows PowerShell 5.1+ and 7.
# Keep this file ASCII-only: PowerShell 5.1 reads BOM-less UTF-8 as the ANSI codepage.
param()

$ErrorActionPreference = 'Continue'
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

# Prefer the project venv so this host runs the same deps as CI / other machines.
$VenvPython = Join-Path $RepoRoot '.venv\Scripts\python.exe'
if (Test-Path $VenvPython) {
    $Python = $VenvPython
    $Pytest = Join-Path $RepoRoot '.venv\Scripts\pytest.exe'
    $Ruff   = Join-Path $RepoRoot '.venv\Scripts\ruff.exe'
    $Mypy   = Join-Path $RepoRoot '.venv\Scripts\mypy.exe'
} else {
    $Python = 'python'
    $Pytest = 'pytest'
    $Ruff   = 'ruff'
    $Mypy   = 'mypy'
}

$Failed  = New-Object System.Collections.Generic.List[string]
$Skipped = New-Object System.Collections.Generic.List[string]

function Step([string]$Name, [scriptblock]$Action) {
    Write-Host "==> $Name"
    & $Action
    if ($LASTEXITCODE -ne 0) {
        $Failed.Add($Name)
    }
}

function Skip([string]$Name, [string]$Reason) {
    Write-Host "==> $Name (SKIP: $Reason)"
    $Skipped.Add("${Name}: ${Reason}")
}

Step 'secrets'        { & $Python "$PSScriptRoot\check_secrets.py" }
Step 'requirements'   { & $Python "$PSScriptRoot\check_requirements.py" }
Step 'fusion-offline' { & $Python "$PSScriptRoot\check_fusion_offline.py" }

if (Test-Path (Join-Path $RepoRoot 'tests')) {
    if ((Test-Path $Pytest) -or (Get-Command 'pytest' -ErrorAction SilentlyContinue)) {
        Step 'tests' { & $Pytest -q }
    } else {
        Skip 'tests' 'pytest not installed'
    }
} else {
    Skip 'tests' 'tests/ not created yet'
}

if ((Test-Path $Ruff) -or (Get-Command 'ruff' -ErrorAction SilentlyContinue)) {
    Step 'lint' { & $Ruff check . }
} else {
    Skip 'lint' 'ruff not installed'
}

if ((Test-Path $Mypy) -or (Get-Command 'mypy' -ErrorAction SilentlyContinue)) {
    Step 'typecheck' { & $Mypy --ignore-missing-imports nightlens }
} else {
    Skip 'typecheck' 'mypy not installed'
}

if (Get-Command 'node' -ErrorAction SilentlyContinue) {
    Write-Host '==> web'
    & node --check "$RepoRoot\web\logic.js"
    $ok = ($LASTEXITCODE -eq 0)
    if ($ok) {
        & node --check "$RepoRoot\web\app.js"
        $ok = ($LASTEXITCODE -eq 0)
    }
    if ($ok) {
        & node --test "$RepoRoot\tests\web\logic.test.js"
        $ok = ($LASTEXITCODE -eq 0)
    }
    if (-not $ok) { $Failed.Add('web') }
} else {
    Skip 'web' 'node not installed'
}

if (Test-Path (Join-Path $RepoRoot 'weights\v1\tardal-dt.pth')) {
    Step 'model-load' { & $Python "$PSScriptRoot\check_tardal_offline.py" }
} else {
    Skip 'model-load' 'weights\v1\tardal-dt.pth not present (D-002 forbids runtime download)'
}

Write-Host ''
if ($Skipped.Count -gt 0) {
    Write-Host 'SKIPPED:'
    foreach ($item in $Skipped) { Write-Host "  - $item" }
}

if ($Failed.Count -gt 0) {
    Write-Host ("FAILED: " + ($Failed -join ', ')) -ForegroundColor Red
    exit 1
}
if ($Skipped.Count -gt 0) {
    Write-Host "checks passed ($($Skipped.Count) skipped)"
} else {
    Write-Host 'all checks passed'
}
exit 0

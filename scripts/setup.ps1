param(
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
$Pinned = '@playwright/cli@0.1.27'
$MinNodeMajor = 22
$RecommendedNodeMajor = 26
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

$pyCmd = $null
$pyPrefix = @()
if (Get-Command python -CommandType Application -ErrorAction SilentlyContinue) {
    $pyCmd = 'python'
} elseif (Get-Command py -CommandType Application -ErrorAction SilentlyContinue) {
    $pyCmd = 'py'
    $pyPrefix = @('-3')
} else {
    Write-Host '[FAIL] Python 3.10+ not found on PATH (do not rely on the Windows Store python3 alias).' -ForegroundColor Red
    exit 1
}

& $pyCmd @pyPrefix -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'
if ($LASTEXITCODE -ne 0) {
    $ver = & $pyCmd @pyPrefix --version 2>&1
    Write-Host "[FAIL] Python 3.10+ is required ($ver)" -ForegroundColor Red
    exit 1
}
Write-Host "[ok] $(& $pyCmd @pyPrefix --version 2>&1)"

if (-not (Get-Command node -CommandType Application -ErrorAction SilentlyContinue)) {
    Write-Host "[FAIL] Node.js $MinNodeMajor+ (node > 25) not found on PATH" -ForegroundColor Red
    exit 1
}
$nodeVer = (& node --version).Trim()
$nodeMajor = [int](($nodeVer -replace '^v', '').Split('.')[0])
if ($nodeMajor -lt $MinNodeMajor) {
    Write-Host "[FAIL] Node.js $nodeVer found; $MinNodeMajor+ is required ($RecommendedNodeMajor+ recommended)" -ForegroundColor Red
    exit 1
} elseif ($nodeMajor -lt $RecommendedNodeMajor) {
    Write-Host "[warn] node $nodeVer (LTS supported; Node.js $RecommendedNodeMajor+ is recommended)" -ForegroundColor Yellow
} else {
    Write-Host "[ok] node $nodeVer"
}

if (-not (Get-Command playwright-cli -CommandType Application -ErrorAction SilentlyContinue)) {
    if ($Install) {
        Write-Host "[info] Installing $Pinned globally..."
        & npm install -g $Pinned
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
    } else {
        Write-Host '[info] Global playwright-cli not found (optional speed boost on Windows).'
        Write-Host "       To install: npm install -g $Pinned  (or re-run: scripts\setup.ps1 -Install)"
    }
}

& $pyCmd @pyPrefix -B (Join-Path $ScriptDir 'webtest.py') doctor
exit $LASTEXITCODE

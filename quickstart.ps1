param(
    [switch]$NoBrowser,
    [switch]$BuildOnly,
    [switch]$WithAsr
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Show-Missing($message) {
    Write-Host ""
    Write-Host "[MISSING] $message" -ForegroundColor Yellow
    exit 1
}

function Open-InfoSort($url) {
    $pf86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
    $chrome = @(
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "$pf86\Google\Chrome\Application\chrome.exe",
        "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($chrome) {
        Start-Process $chrome $url
    } else {
        Start-Process $url
    }
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Show-Missing "uv not found. Install: winget install astral-sh.uv   (https://docs.astral.sh/uv/)"
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Show-Missing "Node.js/npm not found. Install: winget install OpenJS.NodeJS.LTS   (https://nodejs.org/)"
}

$env:UV_CACHE_DIR = Join-Path $root '.uv-cache'

Write-Host "[1/3] Python dependencies (uv sync)..."
if ($WithAsr) {
    uv sync --extra asr
} else {
    uv sync
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Push-Location (Join-Path $root 'frontend')
try {
    if (-not (Test-Path 'node_modules')) {
        Write-Host "[2/3] Frontend dependencies (npm install)..."
        npm install --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        Write-Host "[2/3] Frontend dependencies already installed."
    }
    Write-Host "[3/3] Build frontend (npm run build)..."
    npm run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
finally {
    Pop-Location
}

if ($BuildOnly) {
    Write-Host ""
    Write-Host "Build complete. Start with: uv run python -m infosort serve"
    exit 0
}

$url = 'http://127.0.0.1:8765'
try {
    $health = Invoke-WebRequest "$url/api/health" -UseBasicParsing -TimeoutSec 2
    if ($health.StatusCode -eq 200) {
        Write-Host "InfoSort is already running: $url"
        if (-not $NoBrowser) { Open-InfoSort $url }
        exit 0
    }
} catch {
    # not running yet
}

if (-not $NoBrowser) {
    Start-Job -ScriptBlock {
        param($address)
        Start-Sleep -Seconds 3
        $pf86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
        $chrome = @(
            "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
            "$pf86\Google\Chrome\Application\chrome.exe",
            "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
        ) | Where-Object { Test-Path $_ } | Select-Object -First 1
        if ($chrome) {
            Start-Process $chrome $address
        } else {
            Start-Process $address
        }
    } -ArgumentList $url | Out-Null
}

Write-Host ""
Write-Host "Starting InfoSort at $url"
Write-Host "Press Ctrl+C to stop."
uv run python -m infosort serve
exit $LASTEXITCODE

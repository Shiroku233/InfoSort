# 一键质量门禁：格式 → lint → 类型 → 测试 → 前端类型检查
#
# 用法：
#   .\scripts\check.ps1                 # 全部
#   .\scripts\check.ps1 -SkipFrontend   # 只查后端

[CmdletBinding()]
param([switch]$SkipFrontend)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:UV_CACHE_DIR = Join-Path $root '.uv-cache'

function Step([string]$name, [scriptblock]$command) {
    Write-Host ""
    Write-Host "==> $name" -ForegroundColor Cyan
    & $command
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[FAIL] $name（exit $LASTEXITCODE）" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

Step 'ruff format --check' { uv run ruff format --check . }
Step 'ruff check'          { uv run ruff check . }
Step 'mypy'                { uv run mypy infosort }
Step 'pytest'              { uv run python -m pytest }

if (-not $SkipFrontend) {
    Step 'tsc --noEmit' {
        Push-Location (Join-Path $root 'frontend')
        try {
            npx tsc --noEmit
        }
        finally {
            Pop-Location
        }
    }
}

Write-Host ""
Write-Host "全部通过。" -ForegroundColor Green

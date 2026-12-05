# Rebuild both frontends so they work behind share/gateway.py (single public link).
# Run: powershell -ExecutionPolicy Bypass -File .\share\build.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

Write-Host "Building FaultLab (base=/faultlab/)..." -ForegroundColor Yellow
Push-Location "$root\faultlab-frontend"
$env:VITE_FAULTLAB_API_URL = '/flab'
$env:VITE_SENTINEL_UI_URL = '/sentinel/'
npm.cmd run build -- --base=/faultlab/
Pop-Location

Write-Host "Building Sentinel (base=/sentinel/)..." -ForegroundColor Cyan
Push-Location "$root\sentinel-frontend"
$env:VITE_SENTINEL_API_URL = '/sent'
$env:VITE_FAULTLAB_UI_URL = '/faultlab/'
npm.cmd run build -- --base=/sentinel/
Pop-Location

Write-Host "Done. Restart share/gateway.py to pick up the new bundles." -ForegroundColor Green

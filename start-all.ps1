# Launch all 4 Project Sentinel & FaultLab services locally
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting FaultLab Backend (:8001)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\faultlab-backend'; python main.py"

Write-Host "Starting Sentinel Backend (:8002)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\sentinel-backend'; python main.py"

Write-Host "Starting FaultLab Frontend (:5173)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\faultlab-frontend'; npm.cmd run dev"

Write-Host "Starting Sentinel Frontend (:5174)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\sentinel-frontend'; npm.cmd run dev"

Write-Host "`nAll services launched!" -ForegroundColor Green
Write-Host "FaultLab UI : http://localhost:5173"
Write-Host "Sentinel UI : http://localhost:5174"

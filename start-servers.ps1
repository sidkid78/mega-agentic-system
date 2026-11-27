# start-servers.ps1
# Starts the backend (FastAPI via uv) and frontend (Next.js) servers

$root = $PSScriptRoot

Write-Host "Starting backend server..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$env:PYTHONUTF8='1'; cd '$root\backend'; uv run uvicorn api_server:app --reload --host 0.0.0.0 --port 8010"

Write-Host "Starting frontend server..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\frontend'; npm run dev"

Write-Host ""
Write-Host "Servers launched in separate windows:" -ForegroundColor Green
Write-Host "  Backend  -> http://localhost:8010" -ForegroundColor Yellow
Write-Host "  Frontend -> http://localhost:3000" -ForegroundColor Yellow

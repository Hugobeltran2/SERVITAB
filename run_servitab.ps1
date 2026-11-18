# Script de arranque rapido para PowerShell en Windows
Set-Location $PSScriptRoot

Write-Host "===================================================================" -ForegroundColor Cyan
Write-Host "    Iniciando SERVITAB S.A. de C.V. (Villahermosa, Tabasco)" -ForegroundColor Cyan
Write-Host "===================================================================" -ForegroundColor Cyan

$env:USE_MYSQL = "false"

Write-Host "`n[*] Base de datos activa: SQLite (instance\servitab_water.db)" -ForegroundColor Green
Write-Host "[*] Abriendo http://127.0.0.1:5000 en tu navegador web..." -ForegroundColor Yellow
Write-Host "[*] Para detener el servidor presiona Ctrl + C`n" -ForegroundColor Gray

Start-Process "http://127.0.0.1:5000"
& ".\.venv\Scripts\python.exe" app.py

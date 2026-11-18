@echo off
title SERVITAB - Sistema de Agua Villahermosa
cd /d "%~dp0"

echo ===================================================================
echo     Iniciando SERVITAB S.A. de C.V. (Villahermosa, Tabasco)
echo ===================================================================

:: Forzar uso de base de datos local SQLite precargada
set USE_MYSQL=false

echo.
echo [*] Base de datos activa: SQLite (instance\servitab_water.db)
echo [*] Abriendo http://127.0.0.1:5000 en tu navegador web...
echo [*] Para detener el servidor presiona Ctrl + C
echo.

start http://127.0.0.1:5000
".venv\Scripts\python.exe" app.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [!] Hubo un error al iniciar. Verifica que las dependencias esten instaladas.
    pause
)

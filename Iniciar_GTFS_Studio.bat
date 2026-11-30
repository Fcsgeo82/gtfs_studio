@echo off
chcp 65001 >nul
title GTFS Studio — Engenharia, Validacao e Ordem de Servico
echo ===============================================================
echo   GTFS STUDIO — Plataforma Unificada de Engenharia GTFS e OS
echo ===============================================================
echo.

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERRO] Ambiente virtual .venv nao encontrado em %~dp0
    echo Crie com: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

echo Ativando ambiente virtual e iniciando servidor em rede (porta 8502)...
echo   - Acesso local : http://localhost:8502
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /R /C:"IPv4"') do (
    for /f "tokens=1" %%b in ("%%a") do echo   - Acesso rede  : http://%%b:8502
)
echo.
echo (Mantenha esta janela aberta enquanto utilizar o GTFS Studio)
echo.
".venv\Scripts\python.exe" -m streamlit run streamlit_app.py --server.address 0.0.0.0 --server.port 8502

pause

@echo off
rem Abre a interface grafica (gui.py). Duplo clique ou atalho funcionam de qualquer lugar.
rem Use "Iniciar_Monitor_Precos.bat /silent" (feito pelo .vbs) para nao manter console aberto.
setlocal
cd /d "%~dp0"
set "SILENT=%~1"

rem 1) Ambiente ausente ou quebrado -> setup/reparo automatico
if not exist ".venv\Scripts\pythonw.exe" goto :setup
".venv\Scripts\python.exe" -c "import customtkinter, PIL, playwright, src.service" >nul 2>&1
if errorlevel 1 goto :setup
goto :launch

:setup
echo ==========================================================
echo  Preparando o ambiente (primeira execucao ou reparo)...
echo  Isso pode levar alguns minutos. Nao feche esta janela.
echo ==========================================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_windows.ps1"
if errorlevel 1 goto :erro
".venv\Scripts\python.exe" -c "import customtkinter, PIL, playwright, src.service" >nul 2>&1
if errorlevel 1 goto :erro

:launch
start "" ".venv\Scripts\pythonw.exe" gui.py
exit /b 0

:erro
echo.
echo [ERRO] Nao foi possivel preparar/iniciar o Monitor de Precos.
echo Rode manualmente para ver o erro:  .venv\Scripts\python.exe gui.py
if /i "%SILENT%"=="/silent" (
  powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('Nao foi possivel iniciar o Monitor de Precos. Execute Iniciar_Monitor_Precos.bat para ver os detalhes.','Monitor de Precos','OK','Error')"
) else (
  pause
)
exit /b 1

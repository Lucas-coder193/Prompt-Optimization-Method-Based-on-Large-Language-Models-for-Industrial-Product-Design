@echo off
setlocal
cd /d "%~dp0"
if not defined FORM_PACK set "FORM_PACK=%CD%\..\SD_Program"
set "PY=%FORM_PACK%\sd-webui-aki-v4.9.1\python\python.exe"
if not exist "%PY%" set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not exist "node_modules\three\build\three.module.js" (
    call npm ci --ignore-scripts --no-audit --no-fund
    if errorlevel 1 goto failed
)
if not defined FORM_CODEX for /f "usebackq delims=" %%i in (`powershell.exe -NoProfile -Command "(Get-AppxPackage OpenAI.Codex).InstallLocation"`) do if exist "%%i\app\resources\codex.exe" set "FORM_CODEX=%%i\app\resources\codex.exe"
"%PY%" -X utf8 start.py %*
if not errorlevel 1 exit /b
:failed
echo Please check the setup instructions in README.md.
pause

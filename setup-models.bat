@echo off
setlocal
cd /d "%~dp0"
if not defined FORM_PACK set "FORM_PACK=%CD%\..\SD_Program"
if not defined FORM_SF3D set "FORM_SF3D=%FORM_PACK%\SF3D"
if not defined FORM_PYTHON set "FORM_PYTHON=%FORM_SF3D%\python_embeded\python.exe"
if not exist "%FORM_PYTHON%" (
    echo Set FORM_PYTHON to the Python executable in your SF3D installation.
    exit /b 1
)
"%FORM_PYTHON%" -s -u -X utf8 setup_models.py %*
set "RESULT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %RESULT%

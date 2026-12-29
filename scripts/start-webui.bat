@echo off
setlocal
cd /d "%~dp0\.."

set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if "%PY%"=="" (
  where py >nul 2>&1
  if not errorlevel 1 set "PY=py -3"
)
if "%PY%"=="" (
  where python >nul 2>&1
  if not errorlevel 1 set "PY=python"
)

if "%PY%"=="" (
  echo [ERROR] Python 3.11+ was not found in PATH.
  echo Install Python from https://www.python.org/downloads/ and check "Add python.exe to PATH".
  pause
  exit /b 1
)

echo Starting Lensku Browser Local WebUI (http://127.0.0.1:8760/) ...
%PY% lensku_browser.py webui --open %*
if errorlevel 1 (
  echo.
  echo WebUI exited with an error.
  pause
)
endlocal

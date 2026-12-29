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
  pause
  exit /b 1
)

set "HAS_OPENSSL=0"
where openssl >nul 2>&1 && set "HAS_OPENSSL=1"
if exist "C:\Program Files\Git\usr\bin\openssl.exe" set "HAS_OPENSSL=1"
if exist "C:\Program Files\Git\mingw64\bin\openssl.exe" set "HAS_OPENSSL=1"
if exist "C:\Program Files\OpenSSL-Win64\bin\openssl.exe" set "HAS_OPENSSL=1"

if "%HAS_OPENSSL%"=="1" (
  echo Starting Lensku Browser Detection Lab (HTTPS + TLS JA3/JA4 on https://127.0.0.1:8443/) ...
  %PY% tools\lab-server.py %*
) else (
  echo OpenSSL not found; starting Detection Lab in HTTP mode (http://127.0.0.1:8443/) ...
  %PY% tools\lab-server.py --http %*
)
if errorlevel 1 (
  echo.
  echo Detection Lab exited with an error.
  pause
)
endlocal

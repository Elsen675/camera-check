@echo off
REM Kamera Nezaret Sistemi - Windows baslatma skripti
REM Ilk defe: virtual muhit (.venv) yaradir, paketleri qurasdirir, sonra proqrami basladir.
setlocal
cd /d "%~dp0"
title Kamera Nezaret Sistemi

set "PY="
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
  if not errorlevel 1 set "PY=py -3"
)
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY=python"
  )
)
if not defined PY (
  echo.
  echo [XETA] Python 3.11 ve ya daha yeni versiya tapilmadi.
  echo Yukleyin: https://www.python.org/downloads/
  echo Qurasdirarken "Add python.exe to PATH" qutusunu isaretleyin.
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Virtual muhit yaradilir - .venv ...
  %PY% -m venv .venv
  if errorlevel 1 goto :error
)
set "VPY=.venv\Scripts\python.exe"

REM Paketleri yalniz requirements.txt deyisende qurasdir
fc /b requirements.txt .venv\requirements.installed >nul 2>nul
if errorlevel 1 (
  echo Paketler qurasdirilir. Ilk defe 5-15 deqiqe ceke biler, internet lazimdir...
  "%VPY%" -m pip install --upgrade pip
  "%VPY%" -m pip install -r requirements.txt
  if errorlevel 1 goto :error
  copy /y requirements.txt .venv\requirements.installed >nul
)

if not exist ".env" copy ".env.example" ".env" >nul

echo.
echo Proqram basladilir... Brauzerde http://localhost:8000 acilacaq.
echo Dayandirmaq ucun bu pencerede Ctrl+C basin.
echo.
"%VPY%" -m app %*
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo [XETA] Problem bas verdi. Yuxaridaki mesajlara ve data\app.log faylina baxin.
pause
exit /b 1

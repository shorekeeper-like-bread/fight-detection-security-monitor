@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
title Cai dat - Giam sat an danh
set "PYTHONUTF8=1"
set "PY="

echo.
echo === CAI DAT PHAN MEM GIAM SAT AN DANH ===
echo.

if exist ".venv\Scripts\python.exe" goto have_venv

for %%V in (3.12 3.13 3.11) do call :try_py %%V
if defined PY goto make_venv
python -c "import sys,struct;sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,13) and struct.calcsize('P')==8 else 1)" >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto make_venv

echo [HONG] Khong tim thay Python 64-bit ban 3.11, 3.12 hoac 3.13.
echo        Tai Python 3.12 tai: https://www.python.org/downloads/windows/
echo        Khi cai, nho tich o "Add python.exe to PATH", roi chay lai setup.bat.
goto fail

:make_venv
echo Dung Python: %PY%
echo Dang tao moi truong rieng .venv ...
%PY% -m venv ".venv"
if errorlevel 1 goto fail

:have_venv
".venv\Scripts\python.exe" "tools\install.py"
if errorlevel 1 goto fail

echo.
echo === XONG. Bam dup run.bat de chay phan mem. ===
if not defined NO_PAUSE pause
exit /b 0

:fail
echo.
echo === CAI DAT CHUA XONG. Xem dong [HONG] o tren, sua roi chay lai setup.bat. ===
if not defined NO_PAUSE pause
exit /b 1

:try_py
if defined PY exit /b 0
py -%1 -c "import struct,sys;sys.exit(0 if struct.calcsize('P')==8 else 1)" >nul 2>&1
if not errorlevel 1 set "PY=py -%1"
exit /b 0

@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
title Giam sat an danh - dong cua so nay de tat phan mem
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" goto no_venv
".venv\Scripts\python.exe" -m app.main %*
if errorlevel 1 goto fail
exit /b 0

:no_venv
echo Chua cai dat. Hay bam dup setup.bat truoc.
if not defined NO_PAUSE pause
exit /b 1

:fail
echo.
echo Phan mem dung vi loi. Xem chi tiet trong logs\app.log
if not defined NO_PAUSE pause
exit /b 1

@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
rem Tìm Python: uv -> py launcher -> python trong PATH
set "PY="
for /f "delims=" %%i in ('uv python find --no-project 2^>nul') do set "PY=%%i"
if not defined PY for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%i"
if not defined PY set "PY=python.exe"
rem Mở giao diện bằng pythonw (không hiện cửa sổ console)
set "PYW=%PY:python.exe=pythonw.exe%"
if exist "%PYW%" (
    start "" "%PYW%" click_maker.py %*
) else (
    "%PY%" click_maker.py %*
    if errorlevel 1 pause
)

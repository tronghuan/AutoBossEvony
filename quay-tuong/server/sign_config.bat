@echo off
REM Ky file cau hinh tu xa. Lan dau: sign_config.bat --init
cd /d "%~dp0"
..\..\.venv\Scripts\python.exe sign_config.py %*
pause

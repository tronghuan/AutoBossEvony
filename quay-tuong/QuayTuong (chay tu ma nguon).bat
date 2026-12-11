@echo off
REM Mo giao dien Quay Tuong tu ma nguon (khong can build).
cd /d "%~dp0"
start "" ..\.venv\Scripts\pythonw.exe app.py

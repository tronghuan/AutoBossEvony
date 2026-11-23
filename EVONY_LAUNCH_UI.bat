@echo off
REM ============================================================
REM  EVONY_LAUNCH_UI.bat
REM  Bấm đúp để mở app giao diện Bật / Tắt user Evony.
REM  Dùng uv để chạy trong đúng môi trường của project.
REM ============================================================

REM Chuyển về thư mục chứa file .bat này (để chạy được dù bấm từ đâu)
cd /d "%~dp0"

echo Dang mo Evony Quick Launch UI...
uv run python quick_launch_ui.py

REM Nếu app thoát do lỗi, giữ cửa sổ lại để đọc thông báo
if errorlevel 1 (
    echo.
    echo [Loi] App thoat voi ma loi %errorlevel%.
    pause
)

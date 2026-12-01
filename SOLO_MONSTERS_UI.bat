@echo off
REM ============================================================
REM  SOLO_MONSTERS_UI.bat
REM  Bấm đúp để mở giao diện cấu hình + chạy bot Solo Monsters
REM  (nhiều tài khoản, chọn boss cho từng đạo quân).
REM ============================================================

cd /d "%~dp0solo_monsters"

echo Dang mo Solo Monsters UI...
uv run python bot_ui.py

if errorlevel 1 (
    echo.
    echo [Loi] App thoat voi ma loi %errorlevel%.
    pause
)

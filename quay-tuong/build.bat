@echo off
REM ============================================================
REM  build.bat - dong goi Quay Tuong thanh thu muc dist\QuayTuong
REM  (QuayTuong.exe + _internal) va file nen dist\QuayTuong.zip
REM  Chay: bam dup file nay (can .venv o thu muc goc repo).
REM ============================================================
cd /d "%~dp0"
set PY=..\.venv\Scripts\python.exe
set APPDIR=dist\QuayTuong
set KEEP=build\userdata_backup

REM Giu lai du lieu nguoi dung (PyInstaller xoa sach dist\QuayTuong khi build lai)
if exist %KEEP% rmdir /s /q %KEEP%
mkdir %KEEP%
for %%F in (settings.json state.json) do if exist %APPDIR%\%%F copy /y %APPDIR%\%%F %KEEP%\ >nul
for %%D in (my_templates logs) do if exist %APPDIR%\%%D xcopy /e /i /q /y %APPDIR%\%%D %KEEP%\%%D >nul

%PY% -m PyInstaller --noconfirm --clean --windowed --name QuayTuong ^
  --icon "%~dp0assets\icon.ico" ^
  --add-data "%~dp0templates;templates" ^
  --add-data "%~dp0assets;assets" ^
  --collect-all customtkinter ^
  --collect-all rapidocr_onnxruntime ^
  --collect-binaries onnxruntime ^
  --distpath dist --workpath build --specpath build ^
  app.py
if errorlevel 1 (
    echo [Loi] Build that bai.
    pause
    exit /b 1
)

REM Tra lai du lieu nguoi dung
for %%F in (settings.json state.json) do if exist %KEEP%\%%F copy /y %KEEP%\%%F %APPDIR%\ >nul
for %%D in (my_templates logs) do if exist %KEEP%\%%D xcopy /e /i /q /y %KEEP%\%%D %APPDIR%\%%D >nul

REM File zip chi chua chuong trinh (khong kem settings/token/log cua ban)
if exist dist\QuayTuong.zip del dist\QuayTuong.zip
powershell -NoProfile -Command "Compress-Archive -Path dist\QuayTuong\QuayTuong.exe, dist\QuayTuong\_internal -DestinationPath dist\QuayTuong.zip"
echo.
echo Xong: dist\QuayTuong\QuayTuong.exe  va  dist\QuayTuong.zip
pause

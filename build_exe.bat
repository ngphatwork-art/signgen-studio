@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo === SignGen Studio - build EXE ===
where py >nul 2>nul
if errorlevel 1 (
    echo Chua cai Python. Tai tai python.org va tick "Add python.exe to PATH".
    pause
    exit /b 1
)

echo [1/3] Cai thu vien...
py -3 -m pip install -q -r requirements.txt pyinstaller
if errorlevel 1 goto fail

echo [2/3] Dong goi EXE...
py -3 -m PyInstaller --noconfirm --clean --onefile --noconsole ^
    --name SignGenStudio ^
    --hidden-import PIL._tkinter_finder ^
    app.py
if errorlevel 1 goto fail

echo [3/3] Xong. File: dist\SignGenStudio.exe
pause
exit /b 0

:fail
echo.
echo BUILD THAT BAI. Xem loi phia tren.
pause
exit /b 1

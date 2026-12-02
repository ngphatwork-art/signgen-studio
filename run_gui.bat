@echo off
chcp 65001 >nul
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    echo Chua cai Python. Tai tai python.org va tick "Add python.exe to PATH".
    pause
    exit /b 1
)

echo Dang kiem tra thu vien...
py -3 -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo Cai thu vien that bai. Xem thong bao loi phia tren.
    pause
    exit /b 1
)

py -3 app.py
if errorlevel 1 pause

@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.11 -m venv .venv
if errorlevel 1 exit /b 1
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 exit /b 1
python -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
python -m pip install pyinstaller
if errorlevel 1 exit /b 1
python scripts\build_icons.py
if errorlevel 1 exit /b 1
python scripts\build_icons.py
if errorlevel 1 exit /b 1
pyinstaller --noconfirm --clean packaging\LibraryAI.spec
if errorlevel 1 exit /b 1
python scripts\smoke_frozen_app.py
if errorlevel 1 exit /b 1
echo.
echo Build and startup smoke test completed. Check dist\LibraryAI.
pause

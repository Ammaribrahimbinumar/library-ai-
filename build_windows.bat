@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pyinstaller
pyinstaller --noconfirm --clean packaging\LibraryAI.spec
if errorlevel 1 exit /b 1
python scripts\smoke_frozen_app.py
if errorlevel 1 exit /b 1
echo.
echo Build and startup smoke test completed. Check dist\LibraryAI.
pause

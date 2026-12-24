@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Creating the LibraryAI Python environment...
  py -3.11 -m venv .venv
  if errorlevel 1 (
    echo Python 3.11 or newer is required. Install Python 3.11 and enable the py launcher.
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
  echo Could not update pip.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Dependency installation failed. Check your internet connection and Python installation.
  pause
  exit /b 1
)
echo.
echo Starting LibraryAI at http://127.0.0.1:8000
echo Keep this window open while using the application.
".venv\Scripts\python.exe" -m uvicorn libraryai.main:app --host 127.0.0.1 --port 8000
endlocal

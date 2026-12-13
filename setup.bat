@echo off
rem One-time setup (and again whenever requirements.txt changes): private Python environment + libraries.
cd /d "%~dp0"

rem Already set up with the same requirements? Nothing to do.
if exist ".venv\Scripts\python.exe" if exist ".venv\requirements.installed" (
  fc /b requirements.txt ".venv\requirements.installed" >nul 2>nul && exit /b 0
)

if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul && (set PY=py -3) || (set PY=python)
  %PY% --version >nul 2>nul
  if errorlevel 1 (
    echo Python is not installed. Install Python 3.11 or 3.12 from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" on the first screen, then run this again.
    pause
    exit /b 1
  )
  echo Creating Document Spotlight environment...
  %PY% -m venv .venv || (echo Could not create the environment & pause & exit /b 1)
)

echo Installing libraries (needs internet; the first time is a ~150 MB download)...
rem --isolated ignores any pip settings on this PC (some point pip at a private/NVIDIA server)
".venv\Scripts\python.exe" -m pip --isolated install --disable-pip-version-check --index-url https://pypi.org/simple -r requirements.txt
if errorlevel 1 (
  echo.
  echo Install failed. Check the internet connection and run this again.
  pause
  exit /b 1
)
copy /y requirements.txt ".venv\requirements.installed" >nul

@echo off
rem Document Spotlight launcher. First run sets itself up (needs internet once), later runs start instantly.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" goto launch

where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Install Python 3.12 from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" on the first screen, then run this again.
  pause
  exit /b 1
)
echo Setting up Document Spotlight (one time only)...
%PY% -m venv .venv || (echo Could not create the environment & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || (echo Install failed - check the internet connection & pause & exit /b 1)

:launch
start "" ".venv\Scripts\pythonw.exe" main.py

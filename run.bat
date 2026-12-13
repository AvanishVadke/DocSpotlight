@echo off
rem Document Spotlight launcher. First run sets itself up (needs internet once), later runs start instantly.
cd /d "%~dp0"
call setup.bat
if errorlevel 1 exit /b 1
start "" ".venv\Scripts\pythonw.exe" main.py

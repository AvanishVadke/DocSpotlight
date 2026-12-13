@echo off
rem Optional: builds a standalone DocumentSpotlight.exe (folder: dist\DocumentSpotlight) that needs no Python.
cd /d "%~dp0"
call run.bat >nul 2>nul
".venv\Scripts\python.exe" -m pip install --quiet pyinstaller || (pause & exit /b 1)
".venv\Scripts\pyinstaller.exe" --noconfirm --onedir --windowed --name DocumentSpotlight --collect-all pymupdf main.py
echo.
echo Done. Copy the folder dist\DocumentSpotlight to the target PC and run DocumentSpotlight.exe
pause

@echo off
rem Optional: builds a standalone DocumentSpotlight.exe (folder: dist\DocumentSpotlight) that needs no Python.
rem (Or let GitHub build it for you: see README, "Standalone app".)
cd /d "%~dp0"
call setup.bat
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip --isolated install --disable-pip-version-check --index-url https://pypi.org/simple pyinstaller || (pause & exit /b 1)
".venv\Scripts\pyinstaller.exe" --noconfirm --onedir --windowed --name DocumentSpotlight --icon assets\icon.ico --add-data "assets;assets" --collect-all pymupdf --collect-all rapidocr_onnxruntime --collect-all onnxruntime main.py
echo.
echo Done. Copy the folder dist\DocumentSpotlight to the target PC and run DocumentSpotlight.exe
pause

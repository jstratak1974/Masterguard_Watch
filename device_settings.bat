@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe call install.bat
if not exist .venv\Scripts\python.exe exit /b 1
if errorlevel 1 exit /b 1
start "" ".venv\Scripts\pythonw.exe" "%~dp0desktop.py" --settings

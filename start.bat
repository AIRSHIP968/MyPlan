@echo off
setlocal
cd /d "%~dp0"
if exist "dist\ShishiEdit.exe" (
 start "" "dist\ShishiEdit.exe"
 exit /b
)
if not exist ".venv312\Scripts\pythonw.exe" (
 call setup_env.bat || exit /b 1
)
start "" ".venv312\Scripts\pythonw.exe" main.py

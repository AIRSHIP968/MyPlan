@echo off
setlocal
cd /d "%~dp0"
call setup_env.bat || exit /b 1
".venv312\Scripts\python.exe" tools\build.py || exit /b 1

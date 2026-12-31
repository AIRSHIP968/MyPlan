@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv312\Scripts\python.exe" (
    python -m venv .venv312 || exit /b 1
)
".venv312\Scripts\python.exe" -m pip install -r requirements.txt || exit /b 1
".venv312\Scripts\python.exe" -m pip check || exit /b 1

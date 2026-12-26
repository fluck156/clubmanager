@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Clubmanager: setup and start ===
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -m venv .venv
  ) else (
    where python >nul 2>nul
    if errorlevel 1 goto no_python
    python -m venv .venv
  )
)
if not exist ".venv\Scripts\python.exe" goto error
".venv\Scripts\python.exe" -c "import flask, psycopg" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto error
)
".venv\Scripts\python.exe" start_windows.py
if errorlevel 1 goto error
pause
exit /b 0
:no_python
echo Python 3 is not installed. Install Python from https://www.python.org/downloads/windows/
pause
exit /b 1
:error
echo Setup or start failed. Copy or screenshot the error above.
pause
exit /b 1

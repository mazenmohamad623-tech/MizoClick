@echo off
REM Double-click this file to set up (first time) and start MizoClick.
cd /d "%~dp0"
py -3.11 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 was not found. Install it first, see HOW_TO_RUN.txt
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe py -3.11 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m mizoclick.voice
if errorlevel 1 echo Voice is not ready yet. It will retry the download when you first use it.
echo.
echo MizoClick is running. Keep this window open. Quit from the tray icon.
.venv\Scripts\python.exe run_mizoclick.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo.
echo Something went wrong. Take a screenshot of this window.
pause
exit /b 1

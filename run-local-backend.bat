@echo off
REM ============================================================
REM  WAS Monitor - Local Backend (Flask)
REM  Runs the API server on http://localhost:8088
REM
REM  - All logs go to E:\was_log\backend.log (daily, kept 7 days)
REM    so the console never fills up / freezes.
REM  - If the backend exits or crashes, it is restarted automatically.
REM  - Set LOG_TO_CONSOLE=1 to also print logs here.
REM ============================================================
title WAS Monitor - Backend (8088)
cd /d "%~dp0backend"

echo [WAS Monitor] Installing backend dependencies...
python -m pip install -q -r requirements.txt

:loop
echo.
echo [%date% %time%] Starting Flask backend on http://localhost:8088
echo Log file: E:\was_log\backend.log  (LOG_DIR in .env to change)
echo Close this window to stop.
python app.py
echo [%date% %time%] Backend exited (code %errorlevel%). Restarting in 5 seconds...
timeout /t 5 /nobreak >nul
goto loop

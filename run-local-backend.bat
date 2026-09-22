@echo off
REM ============================================================
REM  WAS Monitor - Local Backend (Flask)
REM  Runs the API server on http://localhost:8088
REM ============================================================
cd /d "%~dp0backend"

echo [WAS Monitor] Installing backend dependencies...
python -m pip install -r requirements.txt

echo.
echo [WAS Monitor] Starting Flask backend on http://localhost:8088
echo Press Ctrl+C in this window to stop.
echo.
python app.py

pause

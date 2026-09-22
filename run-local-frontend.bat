@echo off
REM ============================================================
REM  WAS Monitor - Local Frontend (React + Vite)
REM  Opens the dashboard on http://localhost:5173
REM  ( /api requests are proxied to backend 8088 by vite.config.js )
REM
REM  Requires Node.js LTS  (https://nodejs.org)
REM ============================================================
cd /d "%~dp0frontend"

where node >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Node.js is not installed.
  echo Install Node.js LTS from https://nodejs.org and run this again.
  pause
  exit /b 1
)

if not exist node_modules (
  echo [WAS Monitor] Installing frontend dependencies...
  call npm install
)

echo.
echo [WAS Monitor] Starting Vite dev server on http://localhost:5173
echo Press Ctrl+C in this window to stop.
echo.
call npm run dev

pause

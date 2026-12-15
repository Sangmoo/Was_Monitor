@echo off
REM ============================================================
REM  WAS Monitor - Local Frontend (React + Vite)
REM  Opens the dashboard on http://localhost
REM  ( /api requests are proxied to backend 8088 by vite.config.js )
REM
REM  Requires Node.js LTS  (https://nodejs.org)
REM ============================================================
title WAS Monitor - Frontend (80)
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

REM Disable console QuickEdit mode: clicking in this window would otherwise
REM pause console output and freeze the dev server.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$s='[DllImport(\"kernel32.dll\")]public static extern IntPtr GetStdHandle(int h);[DllImport(\"kernel32.dll\")]public static extern bool GetConsoleMode(IntPtr h,out uint m);[DllImport(\"kernel32.dll\")]public static extern bool SetConsoleMode(IntPtr h,uint m);';$k=Add-Type -MemberDefinition $s -Name K -Namespace W -PassThru;$h=$k::GetStdHandle(-10);$m=0;if($k::GetConsoleMode($h,[ref]$m)){[void]$k::SetConsoleMode($h,(($m -band (-bnot 0x40)) -bor 0x80))}" >nul 2>nul

:loop
echo.
echo [%date% %time%] Starting Vite dev server on http://localhost
echo Close this window to stop.
call npm run dev
echo [%date% %time%] Vite exited. Restarting in 5 seconds...
timeout /t 5 /nobreak >nul
goto loop

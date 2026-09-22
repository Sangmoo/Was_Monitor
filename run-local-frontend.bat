@echo off
REM ============================================================
REM  WAS Monitor - 로컬 프론트엔드(React+Vite) 실행 스크립트
REM  http://localhost:5173 에서 대시보드가 열립니다.
REM  (/api 요청은 vite.config.js 프록시로 백엔드 8088 에 전달)
REM
REM  사전 요구사항: Node.js LTS 설치 (https://nodejs.org)
REM ============================================================
chcp 65001 > nul
cd /d %~dp0frontend

where node >nul 2>nul
if errorlevel 1 (
  echo [오류] Node.js 가 설치되어 있지 않습니다.
  echo        https://nodejs.org 에서 LTS 버전을 설치한 뒤 다시 실행하세요.
  pause
  exit /b 1
)

if not exist node_modules (
  echo [WAS Monitor] 프론트엔드 의존성 설치...
  call npm install
)

echo.
echo [WAS Monitor] Vite 개발 서버 시작 (http://localhost:5173) ...
echo   종료하려면 이 창에서 Ctrl+C 를 누르세요.
echo.
call npm run dev

pause

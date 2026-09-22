@echo off
REM ============================================================
REM  WAS Monitor - 로컬 백엔드(Flask) 실행 스크립트
REM  http://localhost:8088 에서 API 서버가 구동됩니다.
REM ============================================================
chcp 65001 > nul
cd /d %~dp0backend

echo [WAS Monitor] 백엔드 의존성 설치 확인...
python -m pip install -r requirements.txt

echo.
echo [WAS Monitor] Flask 백엔드 시작 (http://localhost:8088) ...
echo   종료하려면 이 창에서 Ctrl+C 를 누르세요.
echo.
python app.py

pause

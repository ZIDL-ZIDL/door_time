@echo off
:: UTF-8 인코딩 설정 (한글 경로 깨짐 방지)
chcp 65001 >nul

set "PY=C:\Users\owner\AppData\Local\Programs\Python\Python312\python.exe"
set "ROOT_DIR=%~dp0"
set "BACKEND_DIR=%ROOT_DIR%backend"
set "FRONTEND_DIR=%ROOT_DIR%frontend"

echo [1/3] FastAPI 백엔드 서버를 구동합니다...
start "FastAPI Backend" cmd /k "chcp 65001 >nul && cd /d "%BACKEND_DIR%" && "%PY%" -m uvicorn main:app --host 127.0.0.1 --port 8000"

echo [2/3] React Vite 프론트엔드 개발 서버를 구동합니다...
start "React Frontend" cmd /k "chcp 65001 >nul && cd /d "%FRONTEND_DIR%" && npm run dev -- --force"

echo [3/3] 대시보드 웹 페이지를 브라우저로 엽니다...
ping 127.0.0.1 -n 4 >nul
start http://localhost:5173/

echo ===================================================
echo  대시보드 실행이 완료되었습니다.
echo  서버 콘솔을 종료하려면 열린 CMD 창들을 닫아주세요.
echo ===================================================
pause

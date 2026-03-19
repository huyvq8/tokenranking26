@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONPATH=%~dp0

echo ============================================
echo  Token Opportunity Ranking Engine
echo  Dashboard: http://localhost:8502
echo  (Doi port: TOKEN_RANKING_PORT=8503 hoac sua config)
echo ============================================
echo.

python app.py
if errorlevel 1 (
    echo.
    echo [Loi] Khong chay duoc. Chay: pip install -r requirements.txt
    pause
    exit /b 1
)

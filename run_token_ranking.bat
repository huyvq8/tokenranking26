@echo off
chcp 65001 >nul
cd /d "%~dp0token_ranking"
if not exist "app.py" (
    echo Khong tim thay token_ranking\app.py
    pause
    exit /b 1
)
set PYTHONPATH=%~dp0token_ranking

echo Chay Token Ranking tu: %CD%
echo Mo trinh duyet: http://localhost:8502
echo.

python app.py
if errorlevel 1 (
    echo.
    echo Chay: cd token_ranking ^&^& pip install -r requirements.txt
    pause
    exit /b 1
)

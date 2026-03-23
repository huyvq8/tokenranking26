@echo off
REM Chay: double-click hoac tu cmd.
REM Ban rong hon (bo payload cycle cuoi): them --compact vao lenh python ben duoi.
chcp 65001 >nul
cd /d "%~dp0"

echo === Token opportunity scanner health (JSON) ===
echo Thu muc: %CD%
echo.

python scripts\report_token_opportunity_scanner_health.py
if errorlevel 1 (
    echo [Loi] report_token_opportunity_scanner_health.py
    pause
    exit /b 1
)

echo.
pause

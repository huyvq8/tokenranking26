@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo === Execution outcomes (168h, trades close + execution_kpi_json) ===
python scripts/report_execution_outcomes.py --hours 168 %*
if errorlevel 1 (
    echo [Loi] report_execution_outcomes
    pause
    exit /b 1
)

echo.
pause

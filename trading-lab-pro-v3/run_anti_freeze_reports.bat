@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo === report_gate_penalty_coverage ===
python scripts/report_gate_penalty_coverage.py
if errorlevel 1 (
    echo [Loi] report_gate_penalty_coverage
    pause
    exit /b 1
)

echo.
echo === report_penalty_tier_outcomes (168h) ===
python scripts/report_penalty_tier_outcomes.py --hours 168
if errorlevel 1 (
    echo [Loi] report_penalty_tier_outcomes
    pause
    exit /b 1
)

echo.
pause

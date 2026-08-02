@echo off
REM ============================================================
REM arXiv AI Infra 推理加速 - 每日论文简报自动生成 (Windows)
REM
REM 用法:
REM   run_daily.bat              # 拉取最近3天论文并生成简报
REM   run_daily.bat --days 7     # 拉取最近7天
REM
REM 定时运行 (Windows Task Scheduler):
REM   schtasks /create /tn "ArxivDaily" /tr "cmd /c E:\Users\liuyuan\code\arxiv-daily\run_daily.bat" /sc daily /st 09:00
REM ============================================================

setlocal enabledelayedexpansion

set SCRIPT_DIR=%~dp0
set SCRIPT_DIR=%SCRIPT_DIR:~0,-1%

for /f "tokens=2 delims==" %%a in ('wmic OS Get localdatetime /value') do set "dt=%%a"
set "TODAY=%dt:~0,4%-%dt:~4,2%-%dt:~6,2%"
set "DATA_FILE=%SCRIPT_DIR%\papers_%TODAY%.json"
set "REPORT_DIR=%SCRIPT_DIR%\reports"

echo =======================================================
echo 📡 arXiv AI Infra 推理加速每日简报 - %TODAY%
echo =======================================================

REM ── Step 1: 拉取论文数据 ─────────────────────────────────
echo.
echo 📥 Step 1/2: 拉取 arXiv 论文...
python "%SCRIPT_DIR%\fetch_papers.py" --output "%DATA_FILE%" %*

if not exist "%DATA_FILE%" (
    echo ❌ 数据文件未生成: %DATA_FILE%
    pause
    exit /b 1
)

REM 用 Python 读 JSON 获取论文数
for /f %%i in ('python -c "import json; print(json.load(open('%DATA_FILE%'))['total_papers'])"') do set PAPER_COUNT=%%i
echo    → %PAPER_COUNT% 篇论文已保存到 %DATA_FILE%

REM ── Step 2: AI 生成简报 ──────────────────────────────────
echo.
echo 🤖 Step 2/2: 调用 Claude 生成简报...
mkdir "%REPORT_DIR%" 2>nul

claude -p "/paper-brief %DATA_FILE%"

if exist "%REPORT_DIR%\%TODAY%.md" (
    echo.
    echo ✅ 简报已生成: %REPORT_DIR%\%TODAY%.md
    echo =======================================================
) else (
    echo ⚠️  简报文件未生成，请检查 Claude 输出
    echo    你也可以手动运行: claude -p "/paper-brief %DATA_FILE%"
)

pause

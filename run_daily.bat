@echo off
REM ============================================================
REM PaperLook - AI Infra 推理加速每日论文日报 (Windows)
REM
REM 用法:
REM   run_daily.bat              # 最近 3 天
REM   run_daily.bat --days 7     # 参数透传给 fetch_papers.py
REM
REM 定时运行 (Task Scheduler)：任务计划程序不继承你的用户环境变量，
REM 邮件推送所需的 PAPERLOOK_* 需设为系统环境变量。
REM   schtasks /create /tn "PaperLook" /tr "cmd /c C:\path\to\PaperLook\run_daily.bat" /sc daily /st 09:07
REM ============================================================

setlocal

REM cd 到仓库根：claude 只从当前工作目录所属项目里找 .claude\commands\
cd /d "%~dp0"

REM 与 Python 侧统一用 UTC 日期，否则文件名对不上
for /f %%i in ('python -c "from datetime import datetime,timezone;print(datetime.now(timezone.utc).strftime('%%Y-%%m-%%d'))"') do set "TODAY=%%i"
set "DATA_FILE=work\papers_%TODAY%.json"
set "REPORT_FILE=reports\%TODAY%.md"

echo =======================================================
echo PaperLook - AI Infra 推理加速日报 - %TODAY%
echo =======================================================

echo.
echo [Step 1/3] 抓取 arXiv 论文...
python fetch_papers.py %*
if errorlevel 1 goto :fail

if not exist "%DATA_FILE%" (
    echo [ERROR] 数据文件未生成: %DATA_FILE%
    goto :fail
)

for /f %%i in ('python -c "import json;print(json.load(open(r'%DATA_FILE%'))['to_score'])"') do set "COUNT=%%i"
if "%COUNT%"=="0" (
    echo    今日无新论文（都在 seen.json 里了），退出。
    goto :done
)
echo    -^> %COUNT% 篇待打分

echo.
echo [Step 2/3] 调用 Claude 打分并写中文亮点...
if exist work\brief.jsonl del work\brief.jsonl
if exist work\trend.txt del work\trend.txt
claude -p "/paper-brief %DATA_FILE%" --allowedTools "Read,Write,Edit,Glob,Bash"

if not exist work\brief.jsonl (
    echo [ERROR] agent 未产出 work\brief.jsonl
    echo    可手动重试: claude -p "/paper-brief %DATA_FILE%"
    goto :fail
)

echo.
echo [Step 3/3] 渲染日报并推送邮箱...
python brief.py %TODAY%

echo.
if exist "%REPORT_FILE%" (
    echo [OK] 完成: %REPORT_FILE%
) else (
    echo [WARN] 日报文件未找到: %REPORT_FILE%
)

:done
echo =======================================================
endlocal
exit /b 0

:fail
echo =======================================================
endlocal
exit /b 1

#!/usr/bin/env bash
#
# PaperLook - AI Infra 推理加速每日论文日报 (Linux/macOS)
#
# 用法:
#   ./run_daily.sh              # 最近 3 天
#   ./run_daily.sh --days 7     # 参数透传给 fetch_papers.py
#
# 定时运行 (crontab -e)：注意 cron 环境没有你 shell 里的环境变量，
# 邮件推送所需的 PAPERLOOK_* 要么写在这里，要么在 crontab 里显式导出。
#   7 9 * * * /path/to/PaperLook/run_daily.sh >> /tmp/paperlook.log 2>&1
#
set -euo pipefail

# cd 到仓库根：claude 只会从当前工作目录所属项目里找 .claude/commands/，
# cron 下的 CWD 是任意的，不 cd 的话 /paper-brief 会被当成普通文本发给模型。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 与 fetch_papers.py / brief.py 保持一致，统一用 UTC 日期，否则文件名对不上
TODAY=$(date -u +%Y-%m-%d)
DATA_FILE="work/papers_${TODAY}.json"
REPORT_FILE="reports/${TODAY}.md"

if command -v python3 >/dev/null 2>&1; then
    PY=python3
else
    echo "❌ 未找到 python3（本项目需要 Python 3.10+）" >&2
    exit 1
fi

echo "═══════════════════════════════════════════════"
echo "📡 PaperLook · AI Infra 推理加速日报 - ${TODAY}"
echo "═══════════════════════════════════════════════"

echo ""
echo "📥 Step 1/3: 抓取 arXiv 论文..."
"$PY" fetch_papers.py "$@"

if [ ! -f "${DATA_FILE}" ]; then
    echo "❌ 数据文件未生成: ${DATA_FILE}" >&2
    exit 1
fi

COUNT=$("$PY" -c "import json;print(json.load(open('${DATA_FILE}'))['to_score'])")
if [ "${COUNT}" -eq 0 ]; then
    echo "   今日无新论文（都在 seen.json 里了），退出。"
    exit 0
fi
echo "   → ${COUNT} 篇待打分"

echo ""
echo "🤖 Step 2/3: 调用 Claude 打分并写中文亮点..."
rm -f work/brief.jsonl work/trend.txt
claude -p "/paper-brief ${DATA_FILE}" --allowedTools "Read,Write,Edit,Glob,Bash"

if [ ! -f work/brief.jsonl ]; then
    echo "❌ agent 未产出 work/brief.jsonl，可手动重试: claude -p \"/paper-brief ${DATA_FILE}\"" >&2
    exit 1
fi

echo ""
echo "📄 Step 3/3: 渲染日报并推送邮箱..."
"$PY" brief.py "${TODAY}"

echo ""
if [ -f "${REPORT_FILE}" ]; then
    echo "✅ 完成: ${REPORT_FILE}"
else
    echo "⚠️  日报文件未找到: ${REPORT_FILE}" >&2
fi
echo "═══════════════════════════════════════════════"

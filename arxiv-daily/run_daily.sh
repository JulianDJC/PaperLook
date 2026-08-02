#!/usr/bin/env bash
#
# arXiv AI Infra 推理加速 - 每日论文简报自动生成 (Linux/macOS)
#
# 用法:
#   ./run_daily.sh              # 拉取最近3天论文并生成简报
#   ./run_daily.sh --days 7     # 拉取最近7天
#
# 定时运行 (crontab -e):
#   0 9 * * * /path/to/run_daily.sh >> /tmp/arxiv-daily.log 2>&1
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TODAY=$(date +%Y-%m-%d)
DATA_FILE="${SCRIPT_DIR}/papers_${TODAY}.json"
REPORT_DIR="${SCRIPT_DIR}/reports"

echo "═══════════════════════════════════════════════"
echo "📡 arXiv AI Infra 推理加速每日简报 - ${TODAY}"
echo "═══════════════════════════════════════════════"

# ── Step 1: 拉取论文数据 ─────────────────────────────────
echo ""
echo "📥 Step 1/2: 拉取 arXiv 论文..."
python3 "${SCRIPT_DIR}/fetch_papers.py" \
    --output "${DATA_FILE}" \
    "$@" 2>/dev/null || python "${SCRIPT_DIR}/fetch_papers.py" \
    --output "${DATA_FILE}" \
    "$@"

if [ ! -f "${DATA_FILE}" ]; then
    echo "❌ 数据文件未生成: ${DATA_FILE}"
    exit 1
fi

PAPER_COUNT=$(python3 -c "import json; print(json.load(open('${DATA_FILE}'))['total_papers'])" 2>/dev/null || \
              python -c "import json; print(json.load(open('${DATA_FILE}'))['total_papers'])")
echo "   → ${PAPER_COUNT} 篇论文已保存到 ${DATA_FILE}"

# ── Step 2: AI 生成简报 ──────────────────────────────────
echo ""
echo "🤖 Step 2/2: 调用 Claude 生成简报..."

mkdir -p "${REPORT_DIR}"

claude -p "/paper-brief ${DATA_FILE}" \
    --allowedTools "Read,Write,Edit,Glob" 2>/dev/null || \
claude -p "/paper-brief ${DATA_FILE}"

REPORT_FILE="${REPORT_DIR}/${TODAY}.md"
if [ -f "${REPORT_FILE}" ]; then
    echo ""
    echo "✅ 简报已生成: ${REPORT_FILE}"
    echo "═══════════════════════════════════════════════"
else
    echo "⚠️  简报文件未生成，请检查 Claude 输出"
    echo "   你也可以手动运行: claude -p '/paper-brief ${DATA_FILE}'"
fi

# arXiv Daily - AI Infra 推理加速论文日报

每日自动从 arXiv 拉取 AI Infra 推理加速方向的最新论文，通过 Claude 生成中文简报。

## 跨平台支持

| 组件 | Windows | Linux | macOS |
|------|---------|-------|-------|
| `fetch_papers.py` | ✅ python | ✅ python3 | ✅ python3 |
| 一键运行脚本 | ✅ `run_daily.bat` | ✅ `run_daily.sh` | ✅ `run_daily.sh` |
| `/paper-brief` Skill | ✅ | ✅ | ✅ |

## 快速开始

### 方式一：手动运行

```bash
# 1. 拉取论文数据
python fetch_papers.py          # Linux/macOS
python fetch_papers.py          # Windows (CMD/PowerShell)

# 2. 在 Claude Code 中生成简报
claude -p "/paper-brief papers_$(date +%Y-%m-%d).json"
```

### 方式二：一键运行

```bash
# Linux / macOS
chmod +x run_daily.sh
./run_daily.sh

# Windows
run_daily.bat
```

## 文件结构

```
arxiv-daily/
├── fetch_papers.py              # arXiv API 论文拉取脚本（跨平台）
├── run_daily.sh                 # Linux/macOS 一键运行
├── run_daily.bat                # Windows 一键运行
├── .claude/
│   └── commands/
│       └── paper-brief.md       # Claude Skill: 简报生成
├── reports/                     # 生成的日报 (YYYY-MM-DD.md)
├── papers_YYYY-MM-DD.json       # 拉取的原始数据
└── README.md
```

## 覆盖方向

| 类别 | 关键词 |
|------|--------|
| 🚀 推理服务与调度 | serving, batching, scheduling, vLLM, SGLang |
| ⚡ 投机解码 | speculative decoding, draft model |
| 💾 KV Cache 优化 | KV cache, prefix caching |
| 📐 量化与压缩 | quantization, pruning, compression |
| 🧠 高效注意力 | efficient/sparse/linear attention |
| 🔀 MoE 推理 | mixture of experts |
| 📱 边缘部署 | edge, mobile, on-device |
| 🔧 编译与算子优化 | kernel fusion, operator fusion |
| 📏 长上下文 | long context, paged attention |
| 🎓 蒸馏与小型化 | knowledge distillation |

## 定时运行

### Linux / macOS (crontab)
```bash
crontab -e
# 每天早上 9 点自动运行
0 9 * * * /path/to/arxiv-daily/run_daily.sh >> /tmp/arxiv-daily.log 2>&1
```

### Windows (Task Scheduler)
```cmd
:: 每天早上 9 点自动运行
schtasks /create /tn "ArxivDaily" ^
  /tr "cmd /c E:\Users\liuyuan\code\arxiv-daily\run_daily.bat" ^
  /sc daily /st 09:00
```

## 参数

```bash
python fetch_papers.py --days 7           # 拉取最近7天
python fetch_papers.py --output my.json   # 指定输出文件
python fetch_papers.py --max-results 200  # 每组最多200条
python fetch_papers.py --no-category-filter  # 不过滤分类

# Windows
run_daily.bat --days 7
```

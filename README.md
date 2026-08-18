# PaperLook — AI Infra 推理加速论文日报

每天从 arXiv 拉取 AI 基础设施 / GPU 推理加速方向的新论文，由 Claude 判定相关性并写中文亮点，生成 Markdown 日报并推送到邮箱。

零第三方依赖（只用 Python 标准库），**不需要任何 API key**——打分由 Claude Code 完成。

## 流水线

```
fetch_papers.py  ──▶  work/papers_<日期>.json   抓取 + 去重 + 排序（纯脚本）
                          │
/paper-brief     ──▶  work/brief.jsonl          相关性打分 + 中文亮点（Claude）
                      work/trend.txt
                          │
brief.py         ──▶  reports/<日期>.md         渲染 Markdown + 邮件 HTML，发信（纯脚本）
```

第 1、3 步是普通 Python 脚本，任何调度都能跑；只有第 2 步需要 Claude 在场。

## 快速开始

```bash
# 一键跑完三步
./run_daily.sh                 # Linux / macOS
run_daily.bat                  # Windows

# 或者手动分步
python3 fetch_papers.py
claude -p "/paper-brief work/papers_$(date -u +%F).json"
python3 brief.py
```

## 邮件推送

三个环境变量都设置后才发信，缺任一则只生成本地日报：

```bash
export PAPERLOOK_MAIL_TO="me@example.com"      # 多个收件人用逗号分隔
export PAPERLOOK_SMTP_USER="you@gmail.com"     # 同时作为发件人
export PAPERLOOK_SMTP_PASS="xxxxxxxxxxxxxxxx"  # Gmail 应用专用密码，不是账号密码
```

应用专用密码在 <https://myaccount.google.com/apppasswords> 生成（需先开启两步验证）。
换其它服务商可另设 `PAPERLOOK_SMTP_HOST` / `PAPERLOOK_SMTP_PORT`，但必须是 SSL 端口（如 465）。

密码不要写进仓库任何文件。定时任务的环境不继承你的 shell，记得在 crontab / 任务计划里显式提供。

邮件正文是 HTML（分类分组、可点击标题、中文亮点），并附完整 `.md` 文件。正文和附件由同一份数据渲染，不会出现两边不一致。

## 文件结构

```
PaperLook/
├── config.py                        # 所有可调参数：分类、关键词、阈值、SMTP
├── fetch_papers.py                  # 第 1 步：抓取
├── brief.py                         # 第 3 步：渲染 Markdown + HTML + 发信
├── mailer.py                        # SMTP 发信
├── store.py                         # 共享工具：id 规范化、seen.json 原子读写
├── run_daily.sh / run_daily.bat     # 一键运行
├── .claude/commands/paper-brief.md  # 第 2 步的 Claude 指令（打分契约）
├── reports/<日期>.md                # 生成的日报
└── work/                            # 中间产物 + seen.json（均不入版本控制）
```

## 覆盖方向

10 组标题精确检索（`ti:`）+ 低产分类全量补充（`cs.DC` / `cs.AR` / `cs.PF`）：

| 类别 | 关键词 |
| --- | --- |
| 推理服务与调度 | serving, batching, scheduling, vLLM, SGLang |
| 投机解码 | speculative decoding, draft model |
| KV Cache 优化 | KV cache, prefix caching |
| 量化与压缩 | quantization, pruning, compression |
| 高效注意力 | efficient / sparse / linear attention |
| MoE 推理 | mixture of experts |
| 边缘部署 | edge, mobile, on-device |
| 编译与算子优化 | kernel fusion, operator fusion |
| 长上下文 | long context, paged attention |
| 蒸馏与小型化 | knowledge distillation |

## 相关性怎么定的

两层，各司其职：

1. **`prefilter_score`（脚本，关键词）** — 只用来排序和截断。实测它召回可靠（低分段里没有一篇最终被判为高相关），但精度很差（高分段约三分之二其实不相关），所以**不用它决定收录**。
2. **`score`（Claude，语义）** — 权威判断。`>= SCORE_THRESHOLD`（默认 6）完整展示，2–5 折叠简要列出，0–1 进「待审」表格。

超出单次打分上限（`MAX_PAPERS_TO_SCORE`，默认 150）的尾部论文不会被丢弃，同样进待审表格，保证任何一篇都能在日报里找到。

## 跨天去重

`work/seen.json` 记录已经出过报的 arXiv id，下次抓取自动跳过，避免同一篇论文在 `--days` 窗口内连着好几天重复出现。

- 只有**真正被打过分**的论文才记入 seen，未打分和待审的留到下次重来，不会被静默烧掉。
- 写入用临时文件 + `os.replace`，中途崩溃不会留下截断的 JSON 把后续运行全部卡死。
- 按 arXiv id 的年月前缀保留最近 `SEEN_RETENTION_DAYS`（默认 90）天，不会无限膨胀。
- 它是本机状态，不入版本控制。想在新机器上跑就直接跑，代价只是第一天可能重复几篇。

想重抓已处理过的论文：`python3 fetch_papers.py --ignore-seen`。

## 参数

```bash
python3 fetch_papers.py --days 7               # 拉取最近 7 天
python3 fetch_papers.py --max-results 200      # 每组查询上限
python3 fetch_papers.py --no-category-filter   # 不按 arXiv 分类过滤
python3 fetch_papers.py --ignore-seen          # 忽略去重记录
python3 fetch_papers.py --output my.json       # 指定输出路径

python3 brief.py 2026-08-14                    # 用指定日期的数据补发日报
```

更多可调项见 `config.py`：`CATEGORIES`、`SEARCH_GROUPS`、`CATEGORY_SWEEP`、`SCORE_THRESHOLD`、`MAX_PAPERS_TO_SCORE`、`SEEN_RETENTION_DAYS`、`BRIEF_CATEGORIES`。

## 定时运行

```bash
# Linux / macOS
crontab -e
7 9 * * * /path/to/PaperLook/run_daily.sh >> /tmp/paperlook.log 2>&1
```

```cmd
:: Windows
schtasks /create /tn "PaperLook" ^
  /tr "cmd /c C:\path\to\PaperLook\run_daily.bat" ^
  /sc daily /st 09:07
```

`run_daily.sh` 会先 `cd` 到仓库根目录——`claude` 只从当前工作目录所属项目里查找 `.claude/commands/`，cron 下的工作目录是任意的，不 `cd` 的话 `/paper-brief` 会被当成普通文本发给模型。

## 依赖

Python 3.10+，无第三方包。第 2 步需要已登录的 [Claude Code](https://claude.com/claude-code) CLI。

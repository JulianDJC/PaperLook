#!/usr/bin/env python3
"""第 3 步：把 agent 的打分结果渲染成日报（Markdown + 邮件 HTML），并推送邮箱。

输入（均在 work/ 下）：
  papers_<日期>.json  —— fetch_papers.py 产出，含论文全字段
  brief.jsonl         —— agent 写入，每行一个 JSON 对象：
                         {"arxiv_id","score","category","title_zh","highlight"}
  trend.txt           —— agent 写入的趋势观察（可选）

产物：reports/<日期>.md，更新 work/seen.json，并在配置了邮箱时发信。

Markdown 与邮件 HTML 都由本脚本从同一份数据渲染，因此不可能出现两者不一致。

用法:
    python3 brief.py                # 用今天的 papers 文件
    python3 brief.py 2026-08-14     # 指定日期补发
"""

import json
import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import config
import mailer
import store

BRIEF_FILE = store.WORK / "brief.jsonl"
TREND_FILE = store.WORK / "trend.txt"


def load_brief() -> tuple[dict[str, dict], int]:
    """逐行解析 brief.jsonl。

    用 JSONL 而不是单个 JSON 数组：agent 输出被截断时只损失最后一行，
    而不是让整天的打分工作全部无法解析。
    """
    if not BRIEF_FILE.exists():
        sys.exit(f"缺少 {BRIEF_FILE}，请先让 agent 完成第 2 步打分")

    entries, bad = {}, 0
    for lineno, line in enumerate(BRIEF_FILE.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip().rstrip(",")
        if not line or line in "[]" or line.startswith("```"):
            continue
        try:
            obj = json.loads(line)
            entries[store.normalize_arxiv_id(obj["arxiv_id"])] = obj
        except (json.JSONDecodeError, KeyError, TypeError):
            bad += 1
            print(f"  ⚠ brief.jsonl 第 {lineno} 行无法解析，已跳过")
    return entries, bad


def join(papers: list[dict], brief: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """把打分并回论文。返回 (已打分, 未打分)。

    join 不上的必须出声：agent 手抄 id 出错时，静默 continue 会让论文
    从日报里凭空消失，且没人会发现。
    """
    matched, missing = [], []
    for p in papers:
        entry = brief.get(p["arxiv_id"])
        if entry is None:
            missing.append(p)
            continue
        matched.append(
            {
                **p,
                "score": int(entry.get("score", 0)),
                "category": entry.get("category") or "其他",
                "title_zh": (entry.get("title_zh") or "").strip(),
                "highlight": (entry.get("highlight") or "").strip(),
            }
        )

    unknown = set(brief) - {p["arxiv_id"] for p in papers}
    if unknown:
        print(f"  ⚠ brief.jsonl 里有 {len(unknown)} 个 id 不在候选中（agent 抄错？）: {sorted(unknown)[:5]}")
    return matched, missing


def group_by_category(papers: list[dict]) -> dict[str, list[dict]]:
    order = {c: i for i, c in enumerate(config.BRIEF_CATEGORIES)}
    groups: dict[str, list[dict]] = {}
    for p in papers:
        groups.setdefault(p["category"], []).append(p)
    for items in groups.values():
        items.sort(key=lambda p: p["score"], reverse=True)
    return dict(sorted(groups.items(), key=lambda kv: order.get(kv[0], 99)))


def _authors(paper: dict, limit: int = 3) -> str:
    names = paper["authors"][:limit]
    return ", ".join(names) + (" et al." if len(paper["authors"]) > limit else "")


# ── Markdown ─────────────────────────────────────────────────


def build_markdown(
    fetch_date: str,
    matched: list[dict],
    missing: list[dict],
    deferred: list[dict],
    trend: str,
) -> str:
    top = [p for p in matched if p["score"] >= config.SCORE_THRESHOLD]
    L = [
        "# 📡 AI Infra 推理加速论文日报",
        "",
        f"> 日期: {fetch_date} | 打分论文: {len(matched)} 篇 | "
        f"高相关(≥{config.SCORE_THRESHOLD}): {len(top)} 篇 | 数据来源: arXiv",
        "",
    ]

    if highlights := top[:5]:
        L += ["## ✨ 今日亮点", ""]
        for p in sorted(highlights, key=lambda x: x["score"], reverse=True):
            L.append(f"- **[{p['score']}] {p['title_zh'] or p['title']}** — {p['highlight']}")
            L.append(f"  <{p['abs_url']}>")
        L.append("")

    L += ["## 📚 分类论文", ""]
    for category, items in group_by_category(matched).items():
        full = [p for p in items if p["score"] >= config.SCORE_THRESHOLD]
        brief_items = [p for p in items if 2 <= p["score"] < config.SCORE_THRESHOLD]
        if not full and not brief_items:
            continue
        L += [f"### {category}（{len(full) + len(brief_items)} 篇）", ""]
        for p in full:
            L += [
                f"#### [{p['score']}] {p['title']}",
                "",
                f"- **中文标题**：{p['title_zh'] or '—'}",
                f"- **亮点**：{p['highlight']}",
                f"- **作者**：{_authors(p)} | **分类**：{', '.join(p['categories'][:3])}"
                f" | **提交**：{p['published']}",
                f"- **链接**：[arXiv]({p['abs_url']})"
                + (f" | [PDF]({p['pdf_url']})" if p["pdf_url"] else ""),
                "",
                f"> {p['summary']}",
                "",
            ]
        if brief_items:
            L += ["<details><summary>中等相关（简要）</summary>", ""]
            for p in brief_items:
                L.append(
                    f"- [{p['score']}] [{p['title']}]({p['abs_url']}) — {p['highlight']}"
                )
            L += ["", "</details>", ""]

    if trend:
        L += ["## 📈 趋势观察", "", trend, ""]

    review = (
        [(p, f"agent 打分 {p['score']}") for p in matched if p["score"] < 2]
        + [(p, "未打分") for p in missing]
        + [(p, "超出打分上限") for p in deferred]
    )
    if review:
        L += [
            "## 🤔 待审论文",
            "",
            "以下论文相关性低、未打分或超出单次打分上限，未做正文展示，建议人工扫一眼：",
            "",
            "| 标题 | arXiv | 备注 |",
            "| --- | --- | --- |",
        ]
        for p, note in review:
            title = p["title"].replace("|", "\\|")
            L.append(f"| {title} | [{p['arxiv_id']}]({p['abs_url']}) | {note} |")
        L.append("")

    return "\n".join(L)


# ── 邮件 HTML ────────────────────────────────────────────────


def _badge(score: int) -> str:
    color = "#c0392b" if score >= 9 else "#d35400" if score >= 8 else "#2c6fbb"
    return (
        f'<span style="display:inline-block;background:{color};color:#fff;border-radius:4px;'
        f'padding:1px 8px;font-weight:bold;font-size:13px">{score}</span>'
    )


def build_html(fetch_date: str, matched: list[dict], review_count: int, trend: str) -> str:
    top = [p for p in matched if p["score"] >= config.SCORE_THRESHOLD]
    parts = []

    for category, items in group_by_category(matched).items():
        full = [p for p in items if p["score"] >= config.SCORE_THRESHOLD]
        if not full:
            continue
        parts.append(
            f'<h3 style="border-bottom:1px solid #e1e4e8;padding-bottom:6px;'
            f'margin:28px 0 12px">{escape(category)}</h3>'
        )
        for p in full:
            pdf = (
                f' · <a href="{escape(p["pdf_url"])}" style="color:#0366d6">PDF</a>'
                if p["pdf_url"]
                else ""
            )
            parts.append(
                f"""
<div style="border:1px solid #e1e4e8;border-radius:6px;padding:16px;margin-bottom:14px">
  <div>{_badge(p['score'])}
    <a href="{escape(p['abs_url'])}" style="color:#0366d6;text-decoration:none;
      font-weight:bold;font-size:16px">{escape(p['title'])}</a></div>
  <div style="color:#24292e;font-size:14px;margin:6px 0">{escape(p['title_zh'])}</div>
  <div style="font-size:14px;margin:8px 0">💡 {escape(p['highlight'])}</div>
  <div style="color:#586069;font-size:12px;margin-bottom:8px">
    {escape(_authors(p))} · {escape(', '.join(p['categories'][:3]))} · {escape(p['published'])}{pdf}
  </div>
  <div style="color:#586069;font-size:12px;line-height:1.5">{escape(p['summary'])}</div>
</div>"""
            )

    if not parts:
        parts.append('<p style="color:#586069">今日无高相关论文。</p>')

    trend_block = (
        f'<h3 style="margin:28px 0 8px">📈 趋势观察</h3>'
        f'<p style="font-size:14px;line-height:1.7;color:#24292e">{escape(trend)}</p>'
        if trend
        else ""
    )

    return f"""<html><body style="margin:0;padding:20px;background:#f6f8fa;
  font-family:-apple-system,'Helvetica Neue','PingFang SC',sans-serif">
<div style="max-width:780px;margin:0 auto;background:#fff;padding:24px;border-radius:6px">
  <h2 style="margin:0 0 4px">📡 AI Infra 推理加速论文日报</h2>
  <p style="color:#586069;font-size:13px;margin:0 0 4px">
    {fetch_date} · 打分 {len(matched)} 篇 · 高相关 {len(top)} 篇 · 待审 {review_count} 篇
  </p>
  <p style="color:#586069;font-size:12px;margin:0 0 20px">完整内容（含中等相关与待审清单）见附件 Markdown</p>
  {''.join(parts)}
  {trend_block}
</div>
</body></html>"""


# ── 主流程 ───────────────────────────────────────────────────


def main() -> None:
    fetch_date = (
        sys.argv[1]
        if len(sys.argv) > 1
        else datetime.now(timezone.utc).strftime("%Y-%m-%d")
    )
    papers_path = store.papers_file(fetch_date)
    if not papers_path.exists():
        sys.exit(f"找不到 {papers_path}，请先运行 fetch_papers.py")

    data = json.loads(papers_path.read_text(encoding="utf-8"))
    papers = data["papers"]
    deferred = data.get("deferred_papers", [])

    brief, bad_lines = load_brief()
    matched, missing = join(papers, brief)

    coverage = len(matched) / len(papers) if papers else 1.0
    print(f"📝 打分覆盖率: {len(matched)}/{len(papers)} ({coverage:.0%})")
    if missing:
        print(f"  ⚠ {len(missing)} 篇未打分，已转入待审：{[p['arxiv_id'] for p in missing][:5]}")

    trend = TREND_FILE.read_text(encoding="utf-8").strip() if TREND_FILE.exists() else ""

    report_path = store.REPORTS / f"{fetch_date}.md"
    store.REPORTS.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        build_markdown(fetch_date, matched, missing, deferred, trend), encoding="utf-8"
    )
    top_n = len([p for p in matched if p["score"] >= config.SCORE_THRESHOLD])
    print(f"✅ 日报已生成: {report_path}（高相关 {top_n} 篇）")

    # 只把真正打过分的记入 seen，未打分和待审的留到下次再来一遍
    seen = store.load_seen()
    seen.update(p["arxiv_id"] for p in matched)
    store.save_seen(seen)
    print(f"   seen.json 已更新（共 {len(seen)} 条，保留最近 {config.SEEN_RETENTION_DAYS} 天）")

    review_count = len([p for p in matched if p["score"] < 2]) + len(missing) + len(deferred)
    send_mail(fetch_date, matched, review_count, trend, report_path)

    # 覆盖率过低时以非零码退出，让 cron 日志能看出这次跑得不对
    if coverage < 0.8:
        sys.exit(f"⚠ 打分覆盖率仅 {coverage:.0%}（另有 {bad_lines} 行解析失败），日报已保存但请检查第 2 步")


def send_mail(
    fetch_date: str, matched: list[dict], review_count: int, trend: str, report_path: Path
) -> None:
    if not mailer.mail_configured():
        print("   未配置邮箱环境变量，跳过发信（见 README「邮件推送」）")
        return
    top_n = len([p for p in matched if p["score"] >= config.SCORE_THRESHOLD])
    subject = f"[PaperLook] AI Infra 日报 {fetch_date} · 高相关 {top_n} 篇"
    try:
        mailer.send_report(
            subject, build_html(fetch_date, matched, review_count, trend), report_path
        )
    except Exception as exc:
        print(f"   ⚠ 发信失败（日报已保存在本地）：{exc}")
    else:
        print(f"   已发送至: {', '.join(config.MAIL_TO)}")


if __name__ == "__main__":
    main()

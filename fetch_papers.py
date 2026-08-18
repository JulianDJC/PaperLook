#!/usr/bin/env python3
"""第 1 步：从 arXiv 拉取 AI Infra 推理加速方向的论文，输出待打分 JSON。

只做抓取、去重、排序，不判定相关性——相关性由第 2 步的 agent 给出。

用法:
    python3 fetch_papers.py                  # 最近 3 天
    python3 fetch_papers.py --days 7
    python3 fetch_papers.py --ignore-seen    # 忽略 seen.json，重抓历史
"""

import argparse
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import config
import store

ATOM_NS = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"


def fetch_query(query: str, max_results: int) -> list[dict]:
    params = {
        "search_query": query,
        "start": 0,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = f"{config.ARXIV_API_URL}?{urlencode(params)}"
    req = Request(url, headers={"User-Agent": "PaperLook/2.0"})
    try:
        with urlopen(req, timeout=60) as resp:
            return parse_atom_feed(resp.read().decode("utf-8"))
    except (URLError, HTTPError, TimeoutError, OSError) as exc:
        print(f"  ⚠ 请求失败: {exc}", file=sys.stderr)
        return []


def parse_atom_feed(xml_data: str) -> list[dict]:
    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError as exc:
        print(f"  ⚠ XML 解析失败: {exc}", file=sys.stderr)
        return []

    papers = []
    for entry in root.findall(f"{ATOM_NS}entry"):
        title = " ".join((entry.findtext(f"{ATOM_NS}title") or "").split())
        summary = " ".join((entry.findtext(f"{ATOM_NS}summary") or "").split())
        published = (entry.findtext(f"{ATOM_NS}published") or "")[:10]
        updated = (entry.findtext(f"{ATOM_NS}updated") or "")[:10]

        authors = [
            name.strip()
            for el in entry.findall(f"{ATOM_NS}author")
            if (name := el.findtext(f"{ATOM_NS}name"))
        ]

        raw_id, pdf_url = "", ""
        for link in entry.findall(f"{ATOM_NS}link"):
            href = link.get("href", "")
            if link.get("title") == "pdf":
                pdf_url = href
            elif "abs/" in href:
                raw_id = href.split("abs/")[-1]
        arxiv_id = store.normalize_arxiv_id(raw_id)

        categories = []
        for el in entry.findall(f"{ARXIV_NS}primary_category"):
            if term := el.get("term", ""):
                categories.append(term)
        for el in entry.findall(f"{ATOM_NS}category"):
            term = el.get("term", "")
            if term and term not in categories:
                categories.append(term)

        papers.append(
            {
                "arxiv_id": arxiv_id,
                "title": title,
                "authors": authors,
                "summary": summary,
                "published": published,
                "updated": updated,
                "abs_url": f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else "",
                "pdf_url": pdf_url,
                "categories": categories,
            }
        )
    return papers


def filter_by_date(papers: list[dict], days: int) -> list[dict]:
    """按首次提交日期过滤。

    只看 published，不看 updated：否则一篇几年前的论文今天挂个新版本就会混进
    「今日新论文」，而且每次改版都会再来一次。arXiv 日期是 UTC，cutoff 也用 UTC。
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    return [p for p in papers if p["published"] >= cutoff]


def filter_by_category(papers: list[dict]) -> list[dict]:
    return [p for p in papers if any(c in config.CATEGORIES for c in p["categories"])]


def deduplicate(papers: list[dict]) -> list[dict]:
    seen, unique = set(), []
    for p in papers:
        key = p["arxiv_id"] or p["title"]
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def prefilter_score(paper: dict) -> tuple[int, str]:
    """关键词打分，仅用于排序和截断，不代表最终相关性。

    实测该分数召回可靠（低分段里没有 agent 认可的高相关论文），但精度差
    （高分段约三分之二会被 agent 判为不相关），所以只当排序信号。
    """
    title = paper["title"].lower()
    summary = paper["summary"].lower()
    score, reasons = 1, []

    if hits := [k for k in config.RELEVANT_KEYWORDS if k in title]:
        score += 5
        reasons.append(f"标题: {', '.join(hits[:3])}")
    if hits := [k for k in config.RELEVANT_KEYWORDS if k in summary]:
        score += min(len(hits) * 2, 4)
        reasons.append(f"摘要: {', '.join(hits[:2])}")
    if hits := [k for k in config.EXCLUDE_KEYWORDS if k in title]:
        score -= 5
        reasons.append(f"标题排除: {', '.join(hits[:2])}")
    if hits := [k for k in config.EXCLUDE_KEYWORDS if k in summary]:
        score -= 3
        reasons.append(f"摘要排除: {', '.join(hits[:2])}")

    return max(0, min(10, score)), "; ".join(reasons) or "未匹配任何关键词"


def main() -> None:
    parser = argparse.ArgumentParser(description="arXiv AI Infra 推理加速论文抓取")
    parser.add_argument("--days", type=int, default=3, help="拉取最近 N 天 (默认 3)")
    parser.add_argument("--output", default="", help="输出路径 (默认 work/papers_<日期>.json)")
    parser.add_argument("--max-results", type=int, default=100, help="每组查询上限 (默认 100)")
    parser.add_argument("--no-category-filter", action="store_true", help="不按 arXiv 分类过滤")
    parser.add_argument("--ignore-seen", action="store_true", help="忽略 seen.json，重抓已处理过的论文")
    args = parser.parse_args()

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    output_path = Path(args.output) if args.output else store.papers_file(today)

    queries = [(g["label"], g["query"]) for g in config.SEARCH_GROUPS]
    queries += [(f"分类补充 {c}", f"cat:{c}") for c in config.CATEGORY_SWEEP]

    print("📡 PaperLook · arXiv 抓取")
    print(f"   日期范围: 最近 {args.days} 天（按首次提交，UTC）")
    print(f"   查询数: {len(queries)}   输出: {output_path}")
    print()

    all_papers = []
    for i, (label, query) in enumerate(queries, 1):
        print(f"  [{i}/{len(queries)}] {label} ...", end=" ", flush=True)
        papers = filter_by_date(fetch_query(query, args.max_results), args.days)
        if not args.no_category_filter:
            papers = filter_by_category(papers)
        print(f"{len(papers)} 篇")
        all_papers.extend(papers)
        if i < len(queries):
            time.sleep(config.REQUEST_INTERVAL)

    all_papers = deduplicate(all_papers)
    print(f"\n🔍 去重后 {len(all_papers)} 篇")

    if not args.ignore_seen:
        seen = store.load_seen()
        before = len(all_papers)
        all_papers = [p for p in all_papers if p["arxiv_id"] not in seen]
        print(f"   剔除历史已处理 {before - len(all_papers)} 篇（seen.json 共 {len(seen)} 条）")

    for p in all_papers:
        p["prefilter_score"], p["prefilter_reason"] = prefilter_score(p)
    all_papers.sort(key=lambda p: (p["prefilter_score"], p["published"]), reverse=True)

    # 超出上限的尾部不丢弃，转入待审列表，日报里只列标题和链接
    to_score = all_papers[: config.MAX_PAPERS_TO_SCORE]
    deferred = all_papers[config.MAX_PAPERS_TO_SCORE :]

    dist: dict[int, int] = {}
    for p in all_papers:
        dist[p["prefilter_score"]] = dist.get(p["prefilter_score"], 0) + 1
    print("   prefilter_score 分布:", dict(sorted(dist.items(), reverse=True)))
    if deferred:
        print(f"   超出 {config.MAX_PAPERS_TO_SCORE} 篇上限，{len(deferred)} 篇转入待审")

    store.write_json_atomic(
        output_path,
        {
            "fetch_date": today,
            "date_range_days": args.days,
            "total_papers": len(all_papers),
            "to_score": len(to_score),
            "prefilter_score_distribution": {
                str(k): v for k, v in sorted(dist.items(), reverse=True)
            },
            "queries": [label for label, _ in queries],
            "note": "prefilter_score 只是关键词排序信号；权威相关性由 agent 在第 2 步给出",
            "papers": to_score,
            "deferred_papers": deferred,
        },
    )

    print(f"\n✅ 待打分 {len(to_score)} 篇 → {output_path}")
    if to_score:
        print("\n📋 预览:")
        for p in to_score[:5]:
            print(f"  • [{p['published']}] ({p['prefilter_score']}) {p['title'][:70]}")


if __name__ == "__main__":
    main()

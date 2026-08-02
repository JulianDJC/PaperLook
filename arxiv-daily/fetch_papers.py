#!/usr/bin/env python3
"""
arXiv Paper Fetcher - AI Infra 推理加速方向
从 arXiv API 拉取最近几天的相关论文，输出结构化 JSON。

用法:
    python fetch_papers.py                    # 拉取最近3天
    python fetch_papers.py --days 7           # 拉取最近7天
    python fetch_papers.py --output data.json # 指定输出文件
    python fetch_papers.py --max-results 200  # 限制总数
"""

import argparse
import json
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

# ── arXiv API 配置 ──────────────────────────────────────────────
ARXIV_API_URL = "http://export.arxiv.org/api/query"
ATOM_NS = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"

# arXiv 分类过滤 (cs = Computer Science)
CATEGORIES = {
    "cs.DC",  # Distributed, Parallel, and Cluster Computing
    "cs.LG",  # Machine Learning
    "cs.AI",  # Artificial Intelligence
    "cs.PF",  # Performance
    "cs.AR",  # Hardware Architecture
    "cs.NE",  # Neural and Evolutionary Computing
    "cs.SE",  # Software Engineering (for serving systems)
}

# ── 搜索查询组 ──────────────────────────────────────────────────
# 每组是一个独立的 arXiv 查询，用 OR 组合关键词
# 分多组查询避免单个 query 过长被截断
SEARCH_GROUPS = [
    {
        "label": "推理服务系统",
        "query": "ti:(LLM AND (serving OR inference OR deployment)) OR ti:(model serving) OR ti:(inference system)",
    },
    {
        "label": "投机解码",
        "query": "ti:(speculative decoding) OR ti:(multi-token prediction) OR ti:(draft model)",
    },
    {
        "label": "KV Cache 优化",
        "query": "ti:(KV cache) OR ti:(key-value cache) OR ti:(attention cache) OR ti:(prefix caching)",
    },
    {
        "label": "量化与压缩",
        "query": "ti:(quantization AND (LLM OR model OR weight)) OR ti:(model compression) OR ti:(weight pruning) OR ti:(structured pruning)",
    },
    {
        "label": "高效注意力",
        "query": "ti:(efficient attention) OR ti:(linear attention) OR ti:(sparse attention) OR ti:(FlashAttention)",
    },
    {
        "label": "MoE 推理",
        "query": "ti:(mixture of experts AND inference) OR ti:(MoE AND (routing OR inference))",
    },
    {
        "label": "边缘与端侧部署",
        "query": "ti:(edge inference) OR ti:(on-device inference) OR ti:(mobile inference) OR ti:(tinyML)",
    },
    {
        "label": "推理框架与编译优化",
        "query": "ti:(vLLM) OR ti:(SGLang) OR ti:(TensorRT) OR ti:(ONNX runtime) OR ti:(kernel fusion) OR ti:(operator fusion)",
    },
    {
        "label": "长上下文与批处理",
        "query": "ti:(continuous batching) OR ti:(long context AND (LLM OR transformer)) OR ti:(paged attention)",
    },
    {
        "label": "蒸馏与小型化",
        "query": "ti:(knowledge distillation AND (LLM OR transformer)) OR ti:(model distillation) OR ti:(small language model)",
    },
]

# ── 请求限流 ──────────────────────────────────────────────────
REQUEST_INTERVAL = 3.5  # arXiv API 要求间隔 ≥ 3 秒


def fetch_query(query: str, max_results: int = 100) -> list[dict]:
    """执行单次 arXiv API 查询，返回论文列表"""
    params = {
        "search_query": query,
        "start": 0,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = f"{ARXIV_API_URL}?{urlencode(params)}"
    req = Request(url, headers={"User-Agent": "ArxivDailyFetcher/1.0"})

    try:
        with urlopen(req, timeout=60) as resp:
            xml_data = resp.read().decode("utf-8")
    except (URLError, HTTPError, TimeoutError, OSError) as e:
        print(f"  ⚠ 请求失败: {e}", file=sys.stderr)
        return []

    return parse_atom_feed(xml_data)


def parse_atom_feed(xml_data: str) -> list[dict]:
    """解析 Atom XML 响应为论文字典列表"""
    papers = []
    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError as e:
        print(f"  ⚠ XML 解析失败: {e}", file=sys.stderr)
        return []

    for entry in root.findall(f"{ATOM_NS}entry"):
        title = (entry.findtext(f"{ATOM_NS}title") or "").strip().replace("\n", " ")
        summary = (entry.findtext(f"{ATOM_NS}summary") or "").strip().replace("\n", " ")
        published = entry.findtext(f"{ATOM_NS}published") or ""
        updated = entry.findtext(f"{ATOM_NS}updated") or ""

        authors = []
        for author_el in entry.findall(f"{ATOM_NS}author"):
            name = author_el.findtext(f"{ATOM_NS}name")
            if name:
                authors.append(name.strip())

        # 获取 arXiv ID 和链接
        arxiv_id = ""
        pdf_url = ""
        for link in entry.findall(f"{ATOM_NS}link"):
            href = link.get("href", "")
            if link.get("title") == "pdf":
                pdf_url = href
            elif "abs/" in href:
                arxiv_id = href.split("abs/")[-1]

        # 获取分类
        categories = []
        for cat_el in entry.findall(f"{ARXIV_NS}primary_category"):
            term = cat_el.get("term", "")
            if term:
                categories.append(term)
        for cat_el in entry.findall(f"{ATOM_NS}category"):
            term = cat_el.get("term", "")
            if term and term not in categories:
                categories.append(term)

        papers.append({
            "title": title,
            "authors": authors,
            "summary": summary,
            "published": published[:10],  # YYYY-MM-DD
            "updated": updated[:10],
            "arxiv_id": arxiv_id,
            "abs_url": f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else "",
            "pdf_url": pdf_url,
            "categories": categories,
        })

    return papers


def filter_by_date(papers: list[dict], days: int) -> list[dict]:
    """按发布日期过滤，只保留最近 N 天的论文"""
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    return [p for p in papers if p["published"] >= cutoff or p["updated"] >= cutoff]


def filter_by_category(papers: list[dict]) -> list[dict]:
    """按 arXiv 分类过滤，只保留相关领域"""
    filtered = []
    for p in papers:
        if any(cat in CATEGORIES for cat in p["categories"]):
            filtered.append(p)
    return filtered


# ── 相关性关键词过滤 ──────────────────────────────────────────
# 标题或摘要中包含这些词 → 判定为相关
RELEVANT_KEYWORDS = [
    # 推理加速核心词
    "inference", "serving", "deployment", "decoding", "throughput",
    "latency", "acceleration", "optimization", "speedup", "efficiency",
    # KV Cache & 注意力
    "kv cache", "key-value cache", "attention", "prefill", "paged attention",
    "prefix caching", "kv reuse", "sparse attention", "flashattention",
    # 量化与压缩
    "quantization", "quantize", "quantized", "pruning", "sparsity",
    "compression", "low-bit", "int4", "int8", "fp4", "fp8",
    # 投机解码
    "speculative decoding", "speculative", "draft model", "multi-token",
    # MoE
    "mixture of experts", "moe ", "expert routing", "expert selection",
    # 边缘部署
    "edge ", "on-device", "mobile ", "embedded", "tinyml", "low-power",
    # 编译与算子
    "kernel ", "operator ", "compiler", "fusion", "tensorrt", "sglang",
    "vllm", "onnx", "npu", "accelerator",
    # 长上下文
    "long context", "long-context", "continuous batching",
    # 蒸馏与小型化
    "distillation", "distill", "small language model", "slm",
    # 能耗
    "energy ", "power ", "watt",
]

# 负面关键词 — 包含这些词的论文大概率不相关
EXCLUDE_KEYWORDS = [
    # 安全与隐私（非系统层安全）
    "cybersecurity", "security detection", "threat model", "backdoor",
    "privacy backdoor", "adversarial attack", "jailbreak", "content moderation",
    # 医疗生物
    "clinical risk", "patient", "hospital", "ecg", "eeg", "mri", "ct scan",
    "colonoscopy", "pathology", "drug discovery", "protein", "molecular",
    "cancer", "tumor", "disease", "diagnosis", "surgery", "pharmac",
    # 自然科学
    "quantum computing", "quantum error", "qubit", "qp u", "superconducting",
    "chemical", "molecule", "weather", "climate", "atmospheric",
    # 非推理 ML 方向
    "combinatorial optimization", "constraint solver", "graph neural",
    "causal inference", "fairness", "bias mitigation", "subgroup fairness",
    "time series forecasting", "trajectory prediction", "demand sensing",
    # 社会/人文
    "islamic", "sharia", "gender bias", "demographic bias", "prompt auditing",
    "system prompt audit",
    # 其他明显无关领域
    "stock prediction", "retail demand", "advertising bid",
    "mountain prominence", "sewer network", "pipe severity",
    "avian bone", "zooarchaeology", "radiomics", "tumour",
]


def score_relevance(paper: dict) -> tuple[int, str]:
    """
    给论文打分（0-10），返回 (分数, 匹配原因)。
    不丢弃任何论文 — 所有论文都输出到 JSON，Skill 根据分数决定如何处理。

    评分规则:
    - 标题命中关键词: +5
    - 摘要命中关键词（前3个）: +2 each
    - 标题命中排除词: -5
    - 摘要命中排除词: -3 each
    - 基础分: 1 分（表示"未判定"）
    """
    title = paper["title"].lower()
    summary = paper["summary"].lower()
    score = 1  # 基础分
    reasons = []

    # 标题匹配相关词
    title_matches = [kw for kw in RELEVANT_KEYWORDS if kw.lower() in title]
    if title_matches:
        score += 5
        reasons.append(f"标题: {', '.join(title_matches[:3])}")

    # 摘要匹配相关词
    summary_matches = [kw for kw in RELEVANT_KEYWORDS if kw.lower() in summary]
    if summary_matches:
        score += min(len(summary_matches) * 2, 4)  # 最多+4
        reasons.append(f"摘要: {', '.join(summary_matches[:2])}")

    # 标题命中排除词
    title_excludes = [kw for kw in EXCLUDE_KEYWORDS if kw.lower() in title]
    if title_excludes:
        score -= 5
        reasons.append(f"标题排除: {', '.join(title_excludes[:2])}")

    # 摘要命中排除词
    summary_excludes = [kw for kw in EXCLUDE_KEYWORDS if kw.lower() in summary]
    if summary_excludes:
        score -= 3
        reasons.append(f"摘要排除: {', '.join(summary_excludes[:2])}")

    score = max(0, min(10, score))
    return score, "; ".join(reasons) if reasons else "未匹配任何关键词"


def filter_by_relevance(papers: list[dict]) -> list[dict]:
    """
    不丢弃论文！给每篇论文加 relevance_score。
    Skill 可以根据分数决定处理方式：
    - score >= 5: 重点展示
    - score 2-4: 简要列出
    - score 0-1: 可能不相关，可忽略
    """
    for p in papers:
        score, reason = score_relevance(p)
        p["relevance_score"] = score
        p["relevance_reason"] = reason

    # 打印统计
    by_score = {}
    for p in papers:
        s = p["relevance_score"]
        by_score[s] = by_score.get(s, 0) + 1

    print(f"  📊 相关性分数分布:")
    for s in sorted(by_score.keys(), reverse=True):
        label = "✅ 高相关" if s >= 5 else ("⚠️ 中等相关" if s >= 2 else "❌ 低相关/不相关")
        print(f"    分数 {s}: {by_score[s]} 篇 ({label})")

    return papers


def deduplicate(papers: list[dict]) -> list[dict]:
    """按 arxiv_id 去重"""
    seen = set()
    unique = []
    for p in papers:
        key = p["arxiv_id"] or p["title"]
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def main():
    parser = argparse.ArgumentParser(description="arXiv AI Infra 推理加速论文拉取工具")
    parser.add_argument("--days", type=int, default=3, help="拉取最近N天的论文 (默认3)")
    parser.add_argument("--output", type=str, default="", help="输出 JSON 文件路径 (默认: papers_YYYY-MM-DD.json)")
    parser.add_argument("--max-results", type=int, default=100, help="每组查询最大结果数 (默认100)")
    parser.add_argument("--no-category-filter", action="store_true", help="不过滤分类，保留所有论文")
    args = parser.parse_args()

    today = datetime.now().strftime("%Y-%m-%d")
    script_dir = Path(__file__).resolve().parent
    default_output = script_dir / f"papers_{today}.json"
    output_path = args.output or str(default_output)

    print(f"📡 arXiv AI Infra 推理加速论文拉取")
    print(f"   日期范围: 最近 {args.days} 天")
    print(f"   查询组数: {len(SEARCH_GROUPS)}")
    print(f"   输出文件: {output_path}")
    print()

    all_papers = []
    for i, group in enumerate(SEARCH_GROUPS):
        label = group["label"]
        query = group["query"]
        print(f"  [{i+1}/{len(SEARCH_GROUPS)}] 搜索: {label} ...", end=" ", flush=True)

        papers = fetch_query(query, max_results=args.max_results)
        papers = filter_by_date(papers, args.days)
        if not args.no_category_filter:
            papers = filter_by_category(papers)

        print(f"找到 {len(papers)} 篇")
        all_papers.extend(papers)

        # 限流：避免被 arXiv 封禁
        if i < len(SEARCH_GROUPS) - 1:
            time.sleep(REQUEST_INTERVAL)

    # 去重
    all_papers = deduplicate(all_papers)

    # 相关性评分（不丢弃论文，只打分）
    print(f"\n🔍 相关性评分 (去重后 {len(all_papers)} 篇)...")
    all_papers = filter_by_relevance(all_papers)
    all_papers.sort(key=lambda p: (p["relevance_score"], p["published"]), reverse=True)

    # 输出
    # 统计分数分布
    score_dist = {}
    for p in all_papers:
        s = p["relevance_score"]
        score_dist[s] = score_dist.get(s, 0) + 1

    result = {
        "fetch_date": today,
        "date_range_days": args.days,
        "total_papers": len(all_papers),
        "relevance_score_distribution": {str(k): v for k, v in sorted(score_dist.items(), reverse=True)},
        "search_groups": [g["label"] for g in SEARCH_GROUPS],
        "note": "所有论文保留，relevance_score 表示相关性程度 (0-10)，Skill 可根据此分数筛选",
        "papers": all_papers,
    }

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\n✅ 共拉取 {len(all_papers)} 篇不重复论文 → {output_path}")

    # 打印摘要预览
    if all_papers:
        print(f"\n📋 最新 {min(5, len(all_papers))} 篇预览:")
        for p in all_papers[:5]:
            print(f"  • [{p['published']}] {p['title']}")
            cats = ", ".join(p["categories"][:3])
            print(f"    分类: {cats}")


if __name__ == "__main__":
    main()

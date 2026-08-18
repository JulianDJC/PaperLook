"""共享工具：路径、arXiv id 规范化、seen.json 读写。"""

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import config

BASE = Path(__file__).resolve().parent
WORK = BASE / "work"
REPORTS = BASE / "reports"
SEEN_FILE = WORK / "seen.json"

_VERSION_SUFFIX = re.compile(r"v\d+$")


def normalize_arxiv_id(raw: str) -> str:
    """去掉版本号：2401.01234v3 -> 2401.01234。

    用 rstrip 式正则而不是 split("v")，否则旧式 id（cs/0501001）会被切坏。
    seen.json 与 agent 打分都以规范化后的 id 为键，必须全局一致。
    """
    return _VERSION_SUFFIX.sub("", raw.strip())


def papers_file(fetch_date: str) -> Path:
    return WORK / f"papers_{fetch_date}.json"


def write_json_atomic(path: Path, data) -> None:
    """先写临时文件再 os.replace，避免中途崩溃留下截断的 JSON。

    seen.json 一旦被写坏，后续每次运行都会在 json.loads 抛错而彻底卡死。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(tmp, path)


def load_seen() -> set[str]:
    if not SEEN_FILE.exists():
        return set()
    try:
        return set(json.loads(SEEN_FILE.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"  ⚠ seen.json 无法解析（{exc}），当作空集重新开始")
        return set()


def save_seen(ids: set[str]) -> None:
    """写入 seen.json，并按 arXiv id 的年月前缀裁掉过旧记录。"""
    cutoff = datetime.now(timezone.utc) - timedelta(days=config.SEEN_RETENTION_DAYS)
    cutoff_ym = cutoff.strftime("%y%m")
    kept = {i for i in ids if not _is_older_than(i, cutoff_ym)}
    write_json_atomic(SEEN_FILE, sorted(kept))


def _is_older_than(arxiv_id: str, cutoff_ym: str) -> bool:
    """新式 id 形如 YYMM.NNNNN，前四位可直接按字符串比大小。"""
    head = arxiv_id.split(".")[0]
    if len(head) == 4 and head.isdigit():
        return head < cutoff_ym
    return False  # 旧式 id 无法判断，保守保留
